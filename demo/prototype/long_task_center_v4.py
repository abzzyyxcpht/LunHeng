# Copyright (c) 2026 LunHeng. Apache-2.0.
"""LunHeng V8.0 Round 4 — Direction F: Long-Running Digital Entity Task Center,
Proactive State-Driven Follow-ups & Governed Experience Sedimentation.

Productizes existing LunHeng V8 deterministic engines (without reinventing AgentOS)
into a persistent, auditable, strictly project-isolated Long-Running Research Task
Center aligned with openJiuwen HyperAgent / AgentOS principles:

  1. Strict 9-State Task Lifecycle (`TASK_STATES_V4`):
       pending -> planning -> running -> awaiting_human -> completed
       plus paused, recoverable, failed, cancelled.
     - Enforces `ALLOWED_TASK_TRANSITIONS_V4`.
     - Terminal `completed` when `requires_human_confirmation=True` is ONLY reachable
       via explicit `actor='author'` with `human_approved=True`.
     - Any `model` / `agent` / `system` attempt to approve or complete a human-gated
       task raises `TaskAuthorityError` (subclass of `PermissionError`, HTTP 403).

  2. SQLite WAL Step Checkpointing & Zero-Duplicate Recovery (`v8_long_tasks.sqlite3`):
     - Executes real LunHeng engines step-by-step across a Kahn-validated DAG:
         * `step_1_quality_v2`: `scientific_quality_v2.analyze_scientific_quality_v2`
         * `step_2_expert_collab_v2`: `expert_collaboration_v2.execute_expert_collaboration_v2`
         * `step_3_ticket_sync_v2`: `ticket_workflow_v2.TicketWorkflowStoreV2`
         * `step_4_readiness_and_trace_v3`: `research_innovations_v2` + `agent_trace_observability_v3`
         * `step_5_human_confirmation_gate`: mandatory human author confirmation gate
     - Persists each completed step to `task_step_checkpoints_v4` (UNIQUE(task_id, step_id))
       in SQLite WAL mode.
     - Supports `pause_after_step` (`paused`), `simulate_interrupt_after_step` (`recoverable`),
       and `resume_task(...)` reusing all prior WAL checkpoints with `duplicate_executions == 0`.
     - Writes append-only SHA-256 hash-chained `task_audit_log_v4` guarded by SQLite
       BEFORE UPDATE / BEFORE DELETE triggers.

  3. Proactive State-Driven Follow-ups (`compute_proactive_followups_v4`):
     - Computes 100% real follow-up reminders exclusively from persisted SQLite DB state
       (tickets, long tasks, revision impacts, decision memory). Zero fake background jobs,
       zero fabricated reminders, zero unauthorized outbound messages.

  4. Governed Experience Sedimentation & Rollback (`get_governed_experience_overview_v4`,
     `rollback_experience_or_rule_v4`):
     - Unifies project-isolated `ResearchDecisionMemoryStore` records and `QualityRuleStore`
       candidate / promoted rules with provenance, confidence/effectiveness, applicability
       scope, rule version, human approval status, A/B regression gate status, and
       author-only auditable rollback.
     - Hard invariants: `external_training_allowed=False`,
       `cross_project_sharing_allowed=False`, `unapproved_cannot_enter_production=True`.
"""
from __future__ import annotations

from collections import Counter, deque
from contextlib import contextmanager
import copy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import threading
import time
from typing import Any
from uuid import uuid4

# ---------------------------------------------------------------------------
# Canonical Schemas, Paths & 9-State Lifecycle Constants
# ---------------------------------------------------------------------------

PROTOTYPE_DIR = Path(__file__).resolve().parent
DEMO_ROOT = PROTOTYPE_DIR.parent
DEFAULT_LONG_TASK_DB_PATH = DEMO_ROOT / '.local' / 'v8_long_tasks.sqlite3'

SCHEMA_LONG_TASK_CENTER_V4 = 'lunheng.long-task-center.v8r4'
SCHEMA_PROACTIVE_FOLLOWUPS_V4 = 'lunheng.proactive-followups.v8r4'
SCHEMA_GOVERNED_EXPERIENCE_V4 = 'lunheng.governed-experience.v8r4'
SCHEMA_TASK_AUDIT_CHAIN_V4 = 'lunheng.long-task-audit-chain.v8r4'

# Exact 9-state strict task lifecycle
TASK_STATES_V4: tuple[str, ...] = (
    'pending',
    'planning',
    'running',
    'awaiting_human',
    'paused',
    'recoverable',
    'completed',
    'failed',
    'cancelled',
)

TASK_STATE_LABELS_ZH: dict[str, str] = {
    'pending': '待处理',
    'planning': '规划中',
    'running': '执行中',
    'awaiting_human': '等待人工确认',
    'paused': '暂停',
    'recoverable': '可恢复',
    'completed': '已完成',
    'failed': '失败',
    'cancelled': '已取消',
}

ALLOWED_TASK_TRANSITIONS_V4: dict[str, tuple[str, ...]] = {
    'pending': ('planning', 'cancelled', 'failed'),
    'planning': ('running', 'awaiting_human', 'paused', 'failed', 'cancelled'),
    'running': ('awaiting_human', 'paused', 'recoverable', 'completed', 'failed', 'cancelled'),
    'awaiting_human': ('running', 'completed', 'paused', 'failed', 'cancelled'),
    'paused': ('running', 'cancelled', 'failed'),
    'recoverable': ('running', 'paused', 'cancelled', 'failed'),
    'completed': (),
    'failed': ('recoverable', 'running', 'cancelled'),
    'cancelled': (),
}

TERMINAL_TASK_STATES_V4: frozenset[str] = frozenset({'completed', 'cancelled'})
RESUMABLE_TASK_STATES_V4: frozenset[str] = frozenset({'paused', 'recoverable', 'awaiting_human', 'failed'})
VALID_TASK_ACTORS_V4: tuple[str, ...] = ('author', 'reviewer', 'model', 'agent', 'system')
NON_CONFIRMING_ACTORS_V4: frozenset[str] = frozenset({'model', 'agent', 'system'})

STEP_1_QUALITY_V2 = 'step_1_quality_v2'
STEP_2_EXPERT_COLLAB_V2 = 'step_2_expert_collab_v2'
STEP_3_TICKET_SYNC_V2 = 'step_3_ticket_sync_v2'
STEP_4_READINESS_TRACE_V3 = 'step_4_readiness_and_trace_v3'
STEP_5_HUMAN_GATE = 'step_5_human_confirmation_gate'

TASK_HONESTY_NOTICE_V4 = (
    '《论衡》V8 Round 4 长任务中心严格执行 9 态生命周期、SQLite WAL 检查点零重复恢复与人类终审门禁：'
    '（1）模型/Agent/系统永不可自动确认或将需人工确认的任务流转为已完成（拦截抛出 PermissionError / HTTP 403）；'
    '（2）所有质量、专家协同、工单与就绪评估均调用真实离线确定性引擎，绝不伪造原始数据核验（raw_data_verified=False）或录用概率（predicts_acceptance=False）；'
    '（3）严格按 project_id 物理隔离，跨项目访问返回 404/KeyError 或 0 条记录；'
    '（4）所有状态流转与步骤检查点写入只追加、防篡改 SHA-256 哈希链审计日志。'
)

EXPERIENCE_GOVERNANCE_NOTICE_V4 = (
    '受治理经验沉淀视图严格执行项目物理隔离与审签门禁：'
    'external_training_allowed=False，cross_project_sharing_allowed=False，'
    'unapproved_cannot_enter_production=True；未经回归验证与人类作者显式批准的候选规则严禁进入生产；'
    '所有经验与规则均支持人类作者可审计回滚。'
)


# ---------------------------------------------------------------------------
# Custom Exceptions
# ---------------------------------------------------------------------------

class TaskAuthorityError(PermissionError):
    """Raised when a non-author (model/agent/system) attempts human-only approval/confirmation/rollback."""

    http_status: int = 403

    def __init__(
        self,
        message: str,
        *,
        actor: str = '',
        action: str = '',
        code: str = 'model_cannot_confirm_task',
    ) -> None:
        super().__init__(message)
        self.actor = actor
        self.action = action
        self.code = code
        self.http_status = 403


class InvalidTaskTransitionError(ValueError):
    """Raised when a task state transition violates the strict 9-state matrix."""

    def __init__(
        self,
        message: str,
        *,
        from_status: str = '',
        to_status: str = '',
        allowed: tuple[str, ...] = (),
    ) -> None:
        super().__init__(message)
        self.from_status = from_status
        self.to_status = to_status
        self.allowed = allowed


class HumanConfirmationRequiredError(ValueError):
    """Raised when attempting to finish a human-gated task without explicit human_approved=True."""

    def __init__(self, message: str, *, task_id: str = '') -> None:
        super().__init__(message)
        self.task_id = task_id


# ---------------------------------------------------------------------------
# Internal Helpers
# ---------------------------------------------------------------------------

def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')


def _canonical_json(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def _sha256_json(obj: Any) -> str:
    return hashlib.sha256(_canonical_json(obj).encode('utf-8')).hexdigest()


def _safe_json_loads(raw: Any, default: Any) -> Any:
    if not isinstance(raw, str) or not raw.strip():
        return copy.deepcopy(default)
    try:
        val = json.loads(raw)
        if default is None:
            return val
        return val if isinstance(val, type(default)) else copy.deepcopy(default)
    except ValueError:
        return copy.deepcopy(default)


def _require_project_id(project_id: Any) -> str:
    pid = str(project_id if project_id is not None else '').strip()
    if not pid:
        raise ValueError('project_id 不能为空，长任务中心与经验治理严格按项目隔离。')
    if len(pid) > 128:
        raise ValueError('project_id 长度不能超过 128 个字符。')
    return pid


def _normalize_actor(actor: Any) -> str:
    val = str(actor or '').strip().lower()
    if val not in VALID_TASK_ACTORS_V4:
        raise ValueError(f'无效的操作角色 actor={actor!r}，仅支持 {VALID_TASK_ACTORS_V4}。')
    return val


def _resolve_storage_paths(
    *,
    storage_dir: Path | str | None = None,
    task_db_path: Path | str | None = None,
    workspace_db_path: Path | str | None = None,
    quality_rules_db_path: Path | str | None = None,
    expert_runs_db_path: Path | str | None = None,
) -> dict[str, Path]:
    if storage_dir is not None:
        base = Path(storage_dir).resolve()
    elif task_db_path is not None:
        base = Path(task_db_path).resolve().parent
    else:
        base = DEMO_ROOT / '.local'
    return {
        'long_tasks': Path(task_db_path).resolve() if task_db_path is not None else (base / 'v8_long_tasks.sqlite3'),
        'workspace_v2': Path(workspace_db_path).resolve() if workspace_db_path is not None else (base / 'v8_workspace_v2.sqlite3'),
        'quality_rules': Path(quality_rules_db_path).resolve() if quality_rules_db_path is not None else (base / 'v8_quality_rules.sqlite3'),
        'expert_runs': Path(expert_runs_db_path).resolve() if expert_runs_db_path is not None else (base / 'v8_expert_runs.sqlite3'),
    }


def _validate_plan_dag(steps: list[dict[str, Any]]) -> dict[str, Any]:
    """Validate task plan DAG acyclicity and wave ordering via Kahn's algorithm."""
    step_ids = [str(s['step_id']) for s in steps]
    id_set = set(step_ids)
    if len(id_set) != len(step_ids):
        raise ValueError('任务计划 DAG 包含重复的 step_id。')

    in_degree: dict[str, int] = {sid: 0 for sid in step_ids}
    adj: dict[str, list[str]] = {sid: [] for sid in step_ids}
    for s in steps:
        sid = str(s['step_id'])
        deps = s.get('depends_on') if isinstance(s.get('depends_on'), list) else []
        for dep in deps:
            dep_s = str(dep)
            if dep_s not in id_set:
                raise ValueError(f'任务步骤 {sid!r} 依赖不存在的前置步骤 {dep_s!r}。')
            adj[dep_s].append(sid)
            in_degree[sid] += 1

    queue = deque([sid for sid in step_ids if in_degree[sid] == 0])
    topo: list[str] = []
    waves: list[list[str]] = []
    while queue:
        wave = list(queue)
        queue.clear()
        waves.append(wave)
        for node in wave:
            topo.append(node)
            for nxt in adj[node]:
                in_degree[nxt] -= 1
                if in_degree[nxt] == 0:
                    queue.append(nxt)

    cycle_free = len(topo) == len(step_ids)
    if not cycle_free:
        raise ValueError('任务计划 DAG 存在循环依赖，Kahn 拓扑校验失败。')

    wave_by_step: dict[str, int] = {}
    for w_idx, wave in enumerate(waves, start=1):
        for sid in wave:
            wave_by_step[sid] = w_idx

    return {
        'cycle_free': True,
        'validator': 'kahn_topological_sort',
        'topological_order': topo,
        'waves': waves,
        'wave_by_step': wave_by_step,
    }


def _build_default_plan_steps(*, requires_human_confirmation: bool = True) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    steps: list[dict[str, Any]] = [
        {
            'step_id': STEP_1_QUALITY_V2,
            'title': '深度科研质量审查 V2（学科规则 + 研究设计 + A/B/C 统计 + 6 级主张强度）',
            'engine': 'scientific_quality_v2.analyze_scientific_quality_v2',
            'status': 'pending',
            'elapsed_ms': 0.0,
            'depends_on': [],
            'requires_human_gate': False,
            'execution_count': 0,
        },
        {
            'step_id': STEP_2_EXPERT_COLLAB_V2,
            'title': '动态专家路由、多专家协同与五阶段独立反方审查 V2',
            'engine': 'expert_collaboration_v2.execute_expert_collaboration_v2',
            'status': 'pending',
            'elapsed_ms': 0.0,
            'depends_on': [STEP_1_QUALITY_V2],
            'requires_human_gate': False,
            'execution_count': 0,
        },
        {
            'step_id': STEP_3_TICKET_SYNC_V2,
            'title': '科研问题工单 V2 生成、去重聚类与防篡改审计链落盘',
            'engine': 'ticket_workflow_v2.TicketWorkflowStoreV2.create_tickets_from_quality_and_experts',
            'status': 'pending',
            'elapsed_ms': 0.0,
            'depends_on': [STEP_1_QUALITY_V2, STEP_2_EXPERT_COLLAB_V2],
            'requires_human_gate': False,
            'execution_count': 0,
        },
        {
            'step_id': STEP_4_READINESS_TRACE_V3,
            'title': '投稿就绪智能评估、修订影响分析与 Agent 轨迹审计 V3',
            'engine': 'research_innovations_v2.evaluate_submission_readiness_v2+agent_trace_observability_v3.build_agent_trace_explorer',
            'status': 'pending',
            'elapsed_ms': 0.0,
            'depends_on': [STEP_1_QUALITY_V2, STEP_2_EXPERT_COLLAB_V2, STEP_3_TICKET_SYNC_V2],
            'requires_human_gate': False,
            'execution_count': 0,
        },
    ]
    if requires_human_confirmation:
        steps.append({
            'step_id': STEP_5_HUMAN_GATE,
            'title': '人类作者终审确认与责任签核门禁',
            'engine': 'human_author_confirmation_gate',
            'status': 'pending',
            'elapsed_ms': 0.0,
            'depends_on': [STEP_4_READINESS_TRACE_V3],
            'requires_human_gate': True,
            'execution_count': 0,
        })
    dag_val = _validate_plan_dag(steps)
    for st in steps:
        st['wave'] = dag_val['wave_by_step'][st['step_id']]
    return steps, dag_val


def _extract_quality_risk_findings(quality_result: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract normalized risk items from a real `analyze_scientific_quality_v2` output."""
    items: list[dict[str, Any]] = []
    if not isinstance(quality_result, dict):
        return items
    for ev in (quality_result.get('rule_evaluations') or []):
        if isinstance(ev, dict) and ev.get('status') in ('risk_detected', 'not_reported', 'partial'):
            locs = ev.get('evidence_locators') or []
            quotes = ev.get('verbatim_quotes') or []
            q0 = quotes[0].get('quote', '') if quotes and isinstance(quotes[0], dict) else ''
            items.append({
                'rule_id': ev.get('rule_id', ''),
                'title': ev.get('title_zh') or ev.get('rule_id', ''),
                'status': ev.get('status', ''),
                'risk_level': ev.get('risk_level', 'medium'),
                'paragraph_id': locs[0] if locs else '',
                'verbatim_quote': q0,
                'section': ev.get('discipline', 'quality'),
                'revision_suggestion': ev.get('remediation_hint', ''),
                'uncertainty': ev.get('epistemic_class', ''),
            })
    stats = quality_result.get('statistics') if isinstance(quality_result.get('statistics'), dict) else {}
    for chk in (stats.get('detailed_checks') or []):
        if isinstance(chk, dict) and chk.get('status') in ('conflict', 'needs_review', 'not_recomputable'):
            items.append({
                'rule_id': chk.get('check_id', ''),
                'title': chk.get('check_type', '统计方法关注点'),
                'status': chk.get('status', ''),
                'risk_level': chk.get('severity', 'medium'),
                'paragraph_id': chk.get('locator', ''),
                'verbatim_quote': chk.get('detail', ''),
                'section': 'Statistics',
                'revision_suggestion': chk.get('action_hint', ''),
                'uncertainty': chk.get('epistemic_class', ''),
            })
    claims = quality_result.get('claims') if isinstance(quality_result.get('claims'), dict) else {}
    for cl in (claims.get('claims') or []):
        if isinstance(cl, dict) and cl.get('strength_level') in ('Potentially Overstated', 'Insufficient Evidence', 'Not Verifiable'):
            items.append({
                'rule_id': cl.get('claim_id', ''),
                'title': f'主张边界风险（{cl.get("strength_level")}）',
                'status': cl.get('strength_level', ''),
                'risk_level': 'high' if cl.get('strength_level') == 'Potentially Overstated' else 'medium',
                'paragraph_id': cl.get('paragraph_id', ''),
                'verbatim_quote': cl.get('verbatim_quote', ''),
                'section': 'Claims',
                'revision_suggestion': cl.get('cautious_suggestion', ''),
                'uncertainty': 'B_context_supported_method_concern',
            })
    return items


def _extract_document_evidence_sources(document: dict[str, Any]) -> list[dict[str, Any]]:
    manuscript = document.get('manuscript') if isinstance(document.get('manuscript'), dict) else {}
    title = str(manuscript.get('title') or 'Untitled Manuscript').strip()
    paras = manuscript.get('paragraphs') if isinstance(manuscript.get('paragraphs'), list) else []
    refs = document.get('references') if isinstance(document.get('references'), list) else []
    prov = document.get('provenance') if isinstance(document.get('provenance'), dict) else {}
    sources: list[dict[str, Any]] = [
        {
            'source_type': 'manuscript_text',
            'title': title,
            'paragraph_count': len(paras),
            'reference_count': len(refs),
            'license': str(prov.get('license') or 'author_local_manuscript'),
            'content_sha256': _sha256_json({'title': title, 'paragraphs': [str(p.get('text', '')) for p in paras if isinstance(p, dict)]}),
            'raw_data_included': False,
        }
    ]
    if prov.get('sha256') or prov.get('filename'):
        sources.append({
            'source_type': 'imported_source_provenance',
            'filename': str(prov.get('filename') or ''),
            'sha256': str(prov.get('sha256') or ''),
            'extraction_method': str(prov.get('extraction_method') or 'text_layer'),
        })
    return sources


def _match_step_selector(selector: str | int | None, step_id: str, step_index_1based: int) -> bool:
    if selector is None:
        return False
    if isinstance(selector, int):
        return selector == step_index_1based
    sel_str = str(selector).strip()
    if not sel_str:
        return False
    if sel_str.isdigit():
        return int(sel_str) == step_index_1based
    return sel_str == step_id


def _extract_candidate_project_tag(candidate: dict[str, Any]) -> str | None:
    rule = candidate.get('rule') if isinstance(candidate.get('rule'), dict) else {}
    if isinstance(rule.get('project_id'), str) and rule['project_id'].strip():
        return rule['project_id'].strip()
    notes = str(candidate.get('notes') or '')
    marker = '[project_id='
    if marker in notes:
        rest = notes.split(marker, 1)[1]
        if ']' in rest:
            tag = rest.split(']', 1)[0].strip()
            if tag:
                return tag
    return None


# ---------------------------------------------------------------------------
# Persistent SQLite WAL Long-Running Task Center Store V4
# ---------------------------------------------------------------------------

class LongTaskCenterStoreV4:
    """SQLite WAL store for V8 Round 4 Long-Running Digital Entity Task Center,
    Proactive State-Driven Follow-ups, and Governed Experience Sedimentation.
    """

    def __init__(
        self,
        db_path: Path | str | None = None,
        *,
        storage_dir: Path | str | None = None,
        workspace_db_path: Path | str | None = None,
        quality_rules_db_path: Path | str | None = None,
        expert_runs_db_path: Path | str | None = None,
    ) -> None:
        self.paths = _resolve_storage_paths(
            storage_dir=storage_dir,
            task_db_path=db_path,
            workspace_db_path=workspace_db_path,
            quality_rules_db_path=quality_rules_db_path,
            expert_runs_db_path=expert_runs_db_path,
        )
        self.path = self.paths['long_tasks']
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._wal_mode = 'wal'
        self._init_schema()

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(self.path, timeout=15)
        conn.row_factory = sqlite3.Row
        conn.execute('PRAGMA busy_timeout=15000')
        conn.execute('PRAGMA foreign_keys=ON')
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        valid_states_sql = ', '.join(f"'{s}'" for s in TASK_STATES_V4)
        with self._lock, self._connect() as conn:
            mode_row = conn.execute('PRAGMA journal_mode').fetchone()
            if not mode_row or str(mode_row[0]).lower() != 'wal':
                mode_row = conn.execute('PRAGMA journal_mode=WAL').fetchone()
            self._wal_mode = str(mode_row[0]).lower() if mode_row else 'wal'

            conn.executescript(
                f"""
                CREATE TABLE IF NOT EXISTS long_tasks_v4 (
                    task_id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL CHECK(length(trim(project_id)) > 0),
                    manuscript_key TEXT NOT NULL DEFAULT '',
                    goal TEXT NOT NULL,
                    discipline TEXT NOT NULL DEFAULT '',
                    study_type TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL CHECK(status IN ({valid_states_sql})),
                    document_json TEXT NOT NULL,
                    revised_document_json TEXT NOT NULL DEFAULT 'null',
                    plan_steps_json TEXT NOT NULL,
                    dag_validation_json TEXT NOT NULL DEFAULT '{{}}',
                    current_step TEXT NOT NULL DEFAULT '',
                    completed_steps_json TEXT NOT NULL DEFAULT '[]',
                    pending_steps_json TEXT NOT NULL DEFAULT '[]',
                    experts_involved_json TEXT NOT NULL DEFAULT '{{}}',
                    evidence_sources_json TEXT NOT NULL DEFAULT '[]',
                    risks_and_uncertainty_json TEXT NOT NULL DEFAULT '{{}}',
                    recovery_state_json TEXT NOT NULL DEFAULT '{{}}',
                    requires_human_confirmation INTEGER NOT NULL DEFAULT 1,
                    human_confirmed INTEGER NOT NULL DEFAULT 0,
                    human_confirmed_by TEXT NOT NULL DEFAULT '',
                    human_confirmed_at TEXT NOT NULL DEFAULT '',
                    human_confirmation_note TEXT NOT NULL DEFAULT '',
                    last_executed_at TEXT NOT NULL DEFAULT '',
                    cancel_reason TEXT NOT NULL DEFAULT '',
                    failure_detail TEXT NOT NULL DEFAULT '',
                    audit_chain_head TEXT NOT NULL DEFAULT '{"0" * 64}',
                    metadata_json TEXT NOT NULL DEFAULT '{{}}',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_ltv4_project_updated
                    ON long_tasks_v4(project_id, updated_at DESC);
                CREATE INDEX IF NOT EXISTS idx_ltv4_project_status
                    ON long_tasks_v4(project_id, status);

                CREATE TABLE IF NOT EXISTS task_step_checkpoints_v4 (
                    checkpoint_seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_id TEXT NOT NULL,
                    project_id TEXT NOT NULL CHECK(length(trim(project_id)) > 0),
                    step_id TEXT NOT NULL,
                    engine TEXT NOT NULL,
                    status TEXT NOT NULL,
                    execution_attempt INTEGER NOT NULL DEFAULT 1,
                    elapsed_ms REAL NOT NULL DEFAULT 0.0,
                    input_hash TEXT NOT NULL DEFAULT '',
                    output_hash TEXT NOT NULL DEFAULT '',
                    output_json TEXT NOT NULL DEFAULT '{{}}',
                    created_at TEXT NOT NULL,
                    UNIQUE(task_id, step_id)
                );

                CREATE INDEX IF NOT EXISTS idx_tscv4_task_project
                    ON task_step_checkpoints_v4(task_id, project_id, checkpoint_seq);

                CREATE TABLE IF NOT EXISTS task_audit_log_v4 (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    audit_id TEXT NOT NULL UNIQUE,
                    task_id TEXT NOT NULL,
                    project_id TEXT NOT NULL CHECK(length(trim(project_id)) > 0),
                    action TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    from_status TEXT NOT NULL,
                    to_status TEXT NOT NULL,
                    step_id TEXT NOT NULL DEFAULT '',
                    note TEXT NOT NULL DEFAULT '',
                    payload_json TEXT NOT NULL DEFAULT '{{}}',
                    created_at TEXT NOT NULL,
                    prev_hash TEXT NOT NULL,
                    entry_hash TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_talv4_project_seq
                    ON task_audit_log_v4(project_id, seq);
                CREATE INDEX IF NOT EXISTS idx_talv4_task_seq
                    ON task_audit_log_v4(task_id, seq);

                CREATE TRIGGER IF NOT EXISTS trg_task_audit_v4_no_update
                BEFORE UPDATE ON task_audit_log_v4
                BEGIN
                    SELECT RAISE(ABORT, 'task_audit_log_v4 is append-only and cannot be modified');
                END;

                CREATE TRIGGER IF NOT EXISTS trg_task_audit_v4_no_delete
                BEFORE DELETE ON task_audit_log_v4
                BEGIN
                    SELECT RAISE(ABORT, 'task_audit_log_v4 is append-only and cannot be deleted');
                END;

                CREATE TABLE IF NOT EXISTS experience_item_state_v4 (
                    project_id TEXT NOT NULL CHECK(length(trim(project_id)) > 0),
                    target_type TEXT NOT NULL CHECK(target_type IN ('decision_memory', 'quality_rule', 'candidate_rule')),
                    target_id TEXT NOT NULL,
                    rolled_back INTEGER NOT NULL DEFAULT 0,
                    rolled_back_at TEXT NOT NULL DEFAULT '',
                    rolled_back_by TEXT NOT NULL DEFAULT '',
                    rollback_reason TEXT NOT NULL DEFAULT '',
                    previous_version TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (project_id, target_type, target_id)
                );

                CREATE TABLE IF NOT EXISTS experience_candidate_bindings_v4 (
                    candidate_id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL CHECK(length(trim(project_id)) > 0),
                    rule_id TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS experience_governance_log_v4 (
                    gov_id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL CHECK(length(trim(project_id)) > 0),
                    target_type TEXT NOT NULL CHECK(target_type IN ('decision_memory', 'quality_rule', 'candidate_rule')),
                    target_id TEXT NOT NULL,
                    action TEXT NOT NULL CHECK(action IN ('rollback', 'restore', 'ab_gate_check', 'approve', 'reject', 'register_candidate')),
                    actor TEXT NOT NULL,
                    reason TEXT NOT NULL DEFAULT '',
                    previous_state_json TEXT NOT NULL DEFAULT '{{}}',
                    new_state_json TEXT NOT NULL DEFAULT '{{}}',
                    ab_regression_status TEXT NOT NULL DEFAULT 'not_run',
                    external_training_allowed INTEGER NOT NULL DEFAULT 0 CHECK(external_training_allowed = 0),
                    cross_project_sharing_allowed INTEGER NOT NULL DEFAULT 0 CHECK(cross_project_sharing_allowed = 0),
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_egl_v4_project_created
                    ON experience_governance_log_v4(project_id, created_at DESC);
                """
            )

    # -----------------------------------------------------------------------
    # Internal Audit Chain & Hydration Helpers
    # -----------------------------------------------------------------------

    def _append_audit_locked(
        self,
        conn: sqlite3.Connection,
        *,
        task_id: str,
        project_id: str,
        action: str,
        actor: str,
        from_status: str,
        to_status: str,
        step_id: str = '',
        note: str = '',
        payload: dict[str, Any] | None = None,
        created_at: str | None = None,
    ) -> dict[str, Any]:
        prev_row = conn.execute(
            'SELECT entry_hash FROM task_audit_log_v4 WHERE project_id = ? ORDER BY seq DESC LIMIT 1',
            (project_id,),
        ).fetchone()
        prev_hash = str(prev_row['entry_hash']) if prev_row is not None else ('0' * 64)
        audit_id = 'taud_' + uuid4().hex[:14]
        ts = created_at or _utc_now()
        clean_payload = dict(payload or {})
        payload_str = _canonical_json(clean_payload)
        entry_hash = _sha256_json({
            'audit_id': audit_id,
            'task_id': task_id,
            'project_id': project_id,
            'action': action,
            'actor': actor,
            'from_status': from_status,
            'to_status': to_status,
            'step_id': step_id,
            'note': str(note or ''),
            'payload_json': payload_str,
            'created_at': ts,
            'prev_hash': prev_hash,
        })
        cur = conn.execute(
            """
            INSERT INTO task_audit_log_v4 (
                audit_id, task_id, project_id, action, actor,
                from_status, to_status, step_id, note, payload_json,
                created_at, prev_hash, entry_hash
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                audit_id,
                task_id,
                project_id,
                action,
                actor,
                from_status,
                to_status,
                step_id,
                str(note or ''),
                payload_str,
                ts,
                prev_hash,
                entry_hash,
            ),
        )
        conn.execute(
            'UPDATE long_tasks_v4 SET audit_chain_head = ?, updated_at = ? WHERE task_id = ? AND project_id = ?',
            (entry_hash, ts, task_id, project_id),
        )
        return {
            'seq': int(cur.lastrowid),
            'audit_id': audit_id,
            'task_id': task_id,
            'project_id': project_id,
            'action': action,
            'actor': actor,
            'from_status': from_status,
            'to_status': to_status,
            'step_id': step_id,
            'note': str(note or ''),
            'payload': clean_payload,
            'created_at': ts,
            'prev_hash': prev_hash,
            'entry_hash': entry_hash,
        }

    def _assert_legal_transition(self, from_status: str, to_status: str) -> None:
        allowed = ALLOWED_TASK_TRANSITIONS_V4.get(from_status, ())
        if to_status not in allowed:
            raise InvalidTaskTransitionError(
                f'非法长任务状态跳转：{from_status!r} -> {to_status!r}（当前仅允许 {list(allowed)}）。',
                from_status=from_status,
                to_status=to_status,
                allowed=allowed,
            )

    def _fetch_task_row_strict(self, conn: sqlite3.Connection, task_id: str, project_id: str) -> sqlite3.Row:
        clean_pid = _require_project_id(project_id)
        clean_tid = str(task_id or '').strip()
        if not clean_tid:
            raise KeyError('task_id 不能为空。')
        row = conn.execute(
            'SELECT * FROM long_tasks_v4 WHERE task_id = ? AND project_id = ?',
            (clean_tid, clean_pid),
        ).fetchone()
        if row is None:
            raise KeyError(f'在项目 {clean_pid!r} 中未找到任务 {clean_tid!r}（严格跨项目隔离）。')
        return row

    def _load_audit_entries_locked(self, conn: sqlite3.Connection, task_id: str, project_id: str) -> list[dict[str, Any]]:
        rows = conn.execute(
            'SELECT * FROM task_audit_log_v4 WHERE task_id = ? AND project_id = ? ORDER BY seq ASC',
            (task_id, project_id),
        ).fetchall()
        return [
            {
                'seq': int(r['seq']),
                'audit_id': r['audit_id'],
                'task_id': r['task_id'],
                'project_id': r['project_id'],
                'action': r['action'],
                'actor': r['actor'],
                'from_status': r['from_status'],
                'to_status': r['to_status'],
                'step_id': r['step_id'],
                'note': r['note'],
                'payload': _safe_json_loads(r['payload_json'], {}),
                'created_at': r['created_at'],
                'prev_hash': r['prev_hash'],
                'entry_hash': r['entry_hash'],
            }
            for r in rows
        ]

    def _load_checkpoints_locked(self, conn: sqlite3.Connection, task_id: str, project_id: str) -> dict[str, dict[str, Any]]:
        rows = conn.execute(
            'SELECT * FROM task_step_checkpoints_v4 WHERE task_id = ? AND project_id = ? ORDER BY checkpoint_seq ASC',
            (task_id, project_id),
        ).fetchall()
        out: dict[str, dict[str, Any]] = {}
        for r in rows:
            out[str(r['step_id'])] = {
                'checkpoint_seq': int(r['checkpoint_seq']),
                'step_id': str(r['step_id']),
                'engine': str(r['engine']),
                'status': str(r['status']),
                'execution_attempt': int(r['execution_attempt']),
                'elapsed_ms': float(r['elapsed_ms']),
                'input_hash': str(r['input_hash']),
                'output_hash': str(r['output_hash']),
                'output': _safe_json_loads(r['output_json'], {}),
                'created_at': str(r['created_at']),
            }
        return out

    def _hydrate_task_locked(
        self,
        conn: sqlite3.Connection,
        row: sqlite3.Row,
        *,
        include_step_outputs: bool = False,
    ) -> dict[str, Any]:
        tid = str(row['task_id'])
        pid = str(row['project_id'])
        status = str(row['status'])
        plan_steps = _safe_json_loads(row['plan_steps_json'], [])
        dag_val = _safe_json_loads(row['dag_validation_json'], {})
        completed_steps = _safe_json_loads(row['completed_steps_json'], [])
        pending_steps = _safe_json_loads(row['pending_steps_json'], [])
        experts_involved = _safe_json_loads(row['experts_involved_json'], {})
        evidence_sources = _safe_json_loads(row['evidence_sources_json'], [])
        risks = _safe_json_loads(row['risks_and_uncertainty_json'], {})
        recovery = _safe_json_loads(row['recovery_state_json'], {})
        metadata = _safe_json_loads(row['metadata_json'], {})

        # Enforce hard epistemic invariants on hydration
        risks['raw_data_verified'] = False
        risks['predicts_acceptance'] = False
        risks['acceptance_probability'] = None
        risks.setdefault('hidden_chain_of_thought_fabricated', False)
        risks.setdefault('epistemic_notice', TASK_HONESTY_NOTICE_V4)

        audit_log = self._load_audit_entries_locked(conn, tid, pid)
        checkpoints = self._load_checkpoints_locked(conn, tid, pid)
        step_summaries = {
            sid: {
                'checkpoint_seq': cp['checkpoint_seq'],
                'status': cp['status'],
                'elapsed_ms': cp['elapsed_ms'],
                'output_hash': cp['output_hash'],
                'summary': cp['output'].get('summary', '') if isinstance(cp['output'], dict) else '',
                'created_at': cp['created_at'],
            }
            for sid, cp in checkpoints.items()
        }

        record: dict[str, Any] = {
            'schema': SCHEMA_LONG_TASK_CENTER_V4,
            'task_id': tid,
            'project_id': pid,
            'manuscript_key': str(row['manuscript_key']),
            'goal': str(row['goal']),
            'discipline': str(row['discipline']),
            'study_type': str(row['study_type']),
            'status': status,
            'status_label_zh': TASK_STATE_LABELS_ZH.get(status, status),
            'plan_steps': plan_steps,
            'dag_validation': dag_val,
            'current_step': str(row['current_step']),
            'completed_steps': completed_steps,
            'pending_steps': pending_steps,
            'experts_involved': experts_involved,
            'evidence_sources': evidence_sources,
            'risks_and_uncertainty': risks,
            'last_executed_at': str(row['last_executed_at']),
            'recovery_state': recovery,
            'requires_human_confirmation': bool(row['requires_human_confirmation']),
            'human_confirmation': {
                'confirmed': bool(row['human_confirmed']),
                'confirmed_by': str(row['human_confirmed_by']),
                'confirmed_at': str(row['human_confirmed_at']),
                'note': str(row['human_confirmation_note']),
            },
            'cancel_reason': str(row['cancel_reason']),
            'failure_detail': str(row['failure_detail']),
            'audit_chain_head': str(row['audit_chain_head']),
            'task_audit_log': audit_log,
            'step_outputs_summary': step_summaries,
            'metadata': metadata,
            'created_at': str(row['created_at']),
            'updated_at': str(row['updated_at']),
        }
        if include_step_outputs:
            record['step_outputs'] = {sid: cp['output'] for sid, cp in checkpoints.items()}
        return record

    # -----------------------------------------------------------------------
    # 1. Create & Plan Task (pending -> planning -> paused / awaiting_human / running)
    # -----------------------------------------------------------------------

    def create_and_plan_task(
        self,
        project_id: str,
        goal: str,
        document: dict[str, Any],
        discipline: str | None = None,
        *,
        study_type: str | None = None,
        manuscript_key: str = '',
        revised_document: dict[str, Any] | None = None,
        requires_human_confirmation: bool = True,
        initial_status: str = 'paused',
        actor: str = 'author',
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Create a persistent task, validate its deterministic DAG plan, and transition
        `pending -> planning -> (paused | awaiting_human | running)`.
        """
        clean_pid = _require_project_id(project_id)
        clean_goal = str(goal or '').strip()
        if not clean_goal:
            raise ValueError('任务目标 goal 不能为空。')
        if not isinstance(document, dict) or not isinstance(document.get('manuscript'), dict):
            raise ValueError('document 必须包含有效的 manuscript 对象。')
        clean_actor = _normalize_actor(actor)
        target_post_plan = str(initial_status or 'paused').strip().lower()
        if target_post_plan not in ('paused', 'awaiting_human', 'running'):
            raise ValueError("initial_status 仅支持 'paused'、'awaiting_human' 或 'running'。")

        mkey = str(manuscript_key or document.get('manuscript', {}).get('title') or 'current_manuscript').strip()[:120]
        clean_disc = str(discipline or '').strip()
        clean_st = str(study_type or '').strip()

        plan_steps, dag_val = _build_default_plan_steps(requires_human_confirmation=bool(requires_human_confirmation))
        pending_steps = [s['step_id'] for s in plan_steps]
        current_step = pending_steps[0] if pending_steps else ''

        # Lightweight deterministic expert routing preview (0 LLM calls)
        from prototype.expert_collaboration_v2 import route_experts_v2
        routing_preview = route_experts_v2(
            research_question=clean_goal,
            issue=clean_goal,
            document=document,
            discipline=clean_disc or 'general',
            study_type=clean_st or 'unspecified',
            risk_level='medium',
        )
        planned_selected = [
            {
                'expert_id': str(eid),
                'reason': str((routing_preview.get('routing_reasons') or {}).get(eid) or '规划阶段预路由选中'),
                'executed': False,
            }
            for eid in (routing_preview.get('selected_experts') or [])
        ]
        planned_not_exec = [
            {
                'expert_id': str(u.get('expert_id') or ''),
                'role_name_zh': str(u.get('role_name_zh') or u.get('expert_id') or ''),
                'status': 'not_executed',
                'reason': str(u.get('reason') or '本任务未触发该专家路由条件'),
            }
            for u in (routing_preview.get('unselected_experts') or [])
            if isinstance(u, dict) and u.get('expert_id')
        ]
        experts_involved = {
            'selected': planned_selected,
            'not_executed': planned_not_exec,
            'counter_review_triggered': bool(routing_preview.get('counter_review_triggered', False)),
            'expert_run_id': None,
            'independence_status': 'not_executed',
            'majority_vote_used': False,
        }
        evidence_sources = _extract_document_evidence_sources(document)
        risks_and_uncertainty = {
            'raw_data_verified': False,
            'predicts_acceptance': False,
            'acceptance_probability': None,
            'hidden_chain_of_thought_fabricated': False,
            'high_risk_count': 0,
            'quality_risks': [],
            'unknowns': [
                '离线审稿阶段尚未提供个体级原始实验数据，raw_data_verified 恒为 False。',
                '任务尚未完成全部审查步骤与作者人工确认，不可推定投稿就绪或录用概率。',
            ],
            'revision_impact_invalidated': bool(revised_document is not None),
            'epistemic_notice': TASK_HONESTY_NOTICE_V4,
        }
        recovery_state = {
            'resumable': target_post_plan in ('paused', 'awaiting_human'),
            'checkpoint_seq': 0,
            'reused_steps': [],
            'duplicate_executions': 0,
            'step_execution_counts': {s['step_id']: 0 for s in plan_steps},
            'last_interrupt_reason': '',
            'last_checkpoint_step': '',
            'wal_journal_mode': self._wal_mode,
        }

        tid = 'ltask_' + uuid4().hex[:14]
        now = _utc_now()
        with self._lock, self._connect() as conn:
            # 1) Create in `pending`
            conn.execute(
                """
                INSERT INTO long_tasks_v4 (
                    task_id, project_id, manuscript_key, goal, discipline, study_type, status,
                    document_json, revised_document_json, plan_steps_json, dag_validation_json,
                    current_step, completed_steps_json, pending_steps_json,
                    experts_involved_json, evidence_sources_json, risks_and_uncertainty_json,
                    recovery_state_json, requires_human_confirmation,
                    human_confirmed, human_confirmed_by, human_confirmed_at, human_confirmation_note,
                    last_executed_at, cancel_reason, failure_detail, audit_chain_head,
                    metadata_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?, ?, '[]', ?, ?, ?, ?, ?, ?, 0, '', '', '', '', '', '', ?, ?, ?, ?)
                """,
                (
                    tid,
                    clean_pid,
                    mkey,
                    clean_goal,
                    clean_disc,
                    clean_st,
                    json.dumps(document, ensure_ascii=False),
                    json.dumps(revised_document, ensure_ascii=False) if revised_document is not None else 'null',
                    json.dumps(plan_steps, ensure_ascii=False),
                    json.dumps(dag_val, ensure_ascii=False),
                    current_step,
                    json.dumps(pending_steps, ensure_ascii=False),
                    json.dumps(experts_involved, ensure_ascii=False),
                    json.dumps(evidence_sources, ensure_ascii=False),
                    json.dumps(risks_and_uncertainty, ensure_ascii=False),
                    json.dumps(recovery_state, ensure_ascii=False),
                    1 if requires_human_confirmation else 0,
                    '0' * 64,
                    json.dumps(dict(metadata or {}), ensure_ascii=False),
                    now,
                    now,
                ),
            )
            self._append_audit_locked(
                conn,
                task_id=tid,
                project_id=clean_pid,
                action='create',
                actor=clean_actor,
                from_status='',
                to_status='pending',
                note=f'创建长任务：{clean_goal[:120]}',
                payload={'manuscript_key': mkey, 'requires_human_confirmation': bool(requires_human_confirmation)},
                created_at=now,
            )

            # 2) pending -> planning
            self._assert_legal_transition('pending', 'planning')
            ts_plan = _utc_now()
            conn.execute(
                'UPDATE long_tasks_v4 SET status = ?, updated_at = ? WHERE task_id = ? AND project_id = ?',
                ('planning', ts_plan, tid, clean_pid),
            )
            self._append_audit_locked(
                conn,
                task_id=tid,
                project_id=clean_pid,
                action='plan_dag',
                actor='system',
                from_status='pending',
                to_status='planning',
                note=f'生成 {len(plan_steps)} 步 Kahn-DAG 执行计划（cycle_free=True）',
                payload={'steps': [s['step_id'] for s in plan_steps], 'waves': dag_val['waves']},
                created_at=ts_plan,
            )

            # 3) planning -> target_post_plan (`paused` | `awaiting_human` | `running`)
            self._assert_legal_transition('planning', target_post_plan)
            ts_ready = _utc_now()
            conn.execute(
                'UPDATE long_tasks_v4 SET status = ?, updated_at = ? WHERE task_id = ? AND project_id = ?',
                (target_post_plan, ts_ready, tid, clean_pid),
            )
            self._append_audit_locked(
                conn,
                task_id=tid,
                project_id=clean_pid,
                action='plan_ready',
                actor='system',
                from_status='planning',
                to_status=target_post_plan,
                note=f'任务计划已就绪，进入 {TASK_STATE_LABELS_ZH[target_post_plan]}（{target_post_plan}）',
                payload={'initial_status': target_post_plan},
                created_at=ts_ready,
            )
            row = self._fetch_task_row_strict(conn, tid, clean_pid)
            return self._hydrate_task_locked(conn, row)

    # -----------------------------------------------------------------------
    # 2. Read & List Tasks (Strict Project Isolation)
    # -----------------------------------------------------------------------

    def get_task(
        self,
        task_id: str,
        project_id: str,
        *,
        include_step_outputs: bool = False,
    ) -> dict[str, Any]:
        with self._lock, self._connect() as conn:
            row = self._fetch_task_row_strict(conn, task_id, project_id)
            return self._hydrate_task_locked(conn, row, include_step_outputs=include_step_outputs)

    def list_tasks(
        self,
        project_id: str,
        *,
        status: str | None = None,
        manuscript_key: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        clean_pid = _require_project_id(project_id)
        clauses = ['project_id = ?']
        params: list[Any] = [clean_pid]
        if status is not None and str(status).strip():
            st = str(status).strip().lower()
            if st not in TASK_STATES_V4:
                raise ValueError(f'未知任务状态 status={status!r}，有效状态为 {TASK_STATES_V4}。')
            clauses.append('status = ?')
            params.append(st)
        if manuscript_key is not None and str(manuscript_key).strip():
            clauses.append('manuscript_key = ?')
            params.append(str(manuscript_key).strip())
        params.append(max(1, min(200, int(limit))))
        where_sql = ' AND '.join(clauses)
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                f'SELECT * FROM long_tasks_v4 WHERE {where_sql} ORDER BY updated_at DESC LIMIT ?',
                tuple(params),
            ).fetchall()
            return [self._hydrate_task_locked(conn, r) for r in rows]

    # -----------------------------------------------------------------------
    # 3. Real Step-by-Step Engine Execution with WAL Checkpoints
    # -----------------------------------------------------------------------

    def _run_real_step(
        self,
        *,
        step_id: str,
        project_id: str,
        manuscript_key: str,
        goal: str,
        document: dict[str, Any],
        revised_document: dict[str, Any] | None,
        discipline: str | None,
        study_type: str | None,
        prior_outputs: dict[str, dict[str, Any]],
        budget: dict[str, Any] | None,
        venue_template_id: str,
    ) -> dict[str, Any]:
        """Execute ONE real LunHeng engine step (zero mocks, 0 LLM calls, 0 network calls)."""
        from prototype.agent_trace_observability_v3 import build_agent_trace_explorer
        from prototype.expert_collaboration_v2 import execute_expert_collaboration_v2
        from prototype.quality_rules import QualityRuleStore
        from prototype.research_innovations_v2 import (
            compute_scientific_revision_impact,
            evaluate_submission_readiness_v2,
        )
        from prototype.scientific_quality_v2 import analyze_scientific_quality_v2
        from prototype.ticket_workflow_v2 import TicketWorkflowStoreV2

        if step_id == STEP_1_QUALITY_V2:
            rule_store = QualityRuleStore(self.paths['quality_rules'])
            q_res = analyze_scientific_quality_v2(
                document,
                discipline=discipline or None,
                study_type=study_type or None,
                rule_store=rule_store,
                project_id=project_id,
            )
            findings = _extract_quality_risk_findings(q_res)
            rs = q_res.get('rule_summary') if isinstance(q_res.get('rule_summary'), dict) else {}
            return {
                'engine': 'scientific_quality_v2.analyze_scientific_quality_v2',
                'discipline': str(q_res.get('discipline') or discipline or 'general'),
                'study_type': str(q_res.get('study_type') or study_type or 'unspecified'),
                'quality_result': q_res,
                'findings': findings,
                'high_risk_count': sum(1 for f in findings if f.get('risk_level') in ('high', 'critical')),
                'summary': (
                    f'完成学科 {q_res.get("discipline", "general")}/{q_res.get("study_type", "unspecified")} 质量审查：'
                    f'评估 {rs.get("total_active_rules", 0)} 条规则，检出 {len(findings)} 项质量风险/关注点。'
                ),
            }

        if step_id == STEP_2_EXPERT_COLLAB_V2:
            s1 = prior_outputs.get(STEP_1_QUALITY_V2) or {}
            q_res = s1.get('quality_result') if isinstance(s1.get('quality_result'), dict) else {}
            findings = s1.get('findings') if isinstance(s1.get('findings'), list) else []
            high_risks = [f for f in findings if isinstance(f, dict) and f.get('risk_level') in ('high', 'critical')]
            risk_level = 'high' if (high_risks or q_res.get('has_substantive_quality_risk')) else 'medium'
            top_issue = (
                high_risks[0].get('title') if high_risks else
                (findings[0].get('title') if findings else goal)
            )
            exp_res = execute_expert_collaboration_v2(
                research_question=goal,
                issue=str(top_issue or goal),
                document=document,
                discipline=str(s1.get('discipline') or discipline or 'general'),
                study_type=str(s1.get('study_type') or study_type or 'unspecified'),
                existing_evidence=findings,
                risk_level=risk_level,
                budget=budget,
                db_path=self.paths['expert_runs'],
                allow_live_model=False,
            )
            routing = exp_res.get('routing') if isinstance(exp_res.get('routing'), dict) else {}
            telemetry = exp_res.get('telemetry') if isinstance(exp_res.get('telemetry'), dict) else {}
            ind_audit = exp_res.get('independence_audit') if isinstance(exp_res.get('independence_audit'), dict) else {}
            adj = exp_res.get('adjudication') if isinstance(exp_res.get('adjudication'), dict) else {}
            exec_set = set(str(e) for e in (telemetry.get('actual_agents_invoked') or []))
            reasons = routing.get('routing_reasons') if isinstance(routing.get('routing_reasons'), dict) else {}
            selected = [
                {
                    'expert_id': str(eid),
                    'reason': str(reasons.get(eid) or '由动态路由规则选中'),
                    'executed': str(eid) in exec_set,
                }
                for eid in (routing.get('selected_experts') or [])
            ]
            not_executed: list[dict[str, Any]] = []
            seen_u: set[str] = set()
            for src_list in (routing.get('unselected_experts') or [], telemetry.get('unexecuted_experts') or []):
                for u in src_list:
                    if not isinstance(u, dict):
                        continue
                    eid = str(u.get('expert_id') or '')
                    if not eid or eid in exec_set or eid in seen_u:
                        continue
                    seen_u.add(eid)
                    not_executed.append({
                        'expert_id': eid,
                        'role_name_zh': str(u.get('role_name_zh') or eid),
                        'status': 'not_executed',
                        'reason': str(u.get('reason') or '本任务未触发该专家路由条件'),
                    })
            return {
                'engine': 'expert_collaboration_v2.execute_expert_collaboration_v2',
                'expert_result': exp_res,
                'experts_involved': {
                    'selected': selected,
                    'not_executed': not_executed,
                    'counter_review_triggered': bool(routing.get('counter_review_triggered', False)),
                    'expert_run_id': exp_res.get('run_id'),
                    'independence_status': str(ind_audit.get('independence_status') or 'independence_insufficiently_confirmed'),
                    'independence_label_zh': str(ind_audit.get('independence_label_zh') or '独立性未充分确认'),
                    'majority_vote_used': bool(adj.get('majority_vote_used', False)),
                    'telemetry': {
                        'actual_tokens': telemetry.get('actual_tokens'),
                        'actual_cost_usd': telemetry.get('actual_cost_usd'),
                        'offline_deterministic': True,
                    },
                },
                'summary': (
                    f'完成动态专家协同（run_id={exp_res.get("run_id")}）：'
                    f'执行 {len(exec_set)} 位专家，跳过 {len(not_executed)} 位（not_executed），'
                    f'反方审查触发={bool(routing.get("counter_review_triggered", False))}。'
                ),
            }

        if step_id == STEP_3_TICKET_SYNC_V2:
            s1 = prior_outputs.get(STEP_1_QUALITY_V2) or {}
            s2 = prior_outputs.get(STEP_2_EXPERT_COLLAB_V2) or {}
            q_res = s1.get('quality_result') if isinstance(s1.get('quality_result'), dict) else {}
            exp_res = s2.get('expert_result') if isinstance(s2.get('expert_result'), dict) else None
            t_store = TicketWorkflowStoreV2(self.paths['workspace_v2'])
            gen = t_store.create_tickets_from_quality_and_experts(
                project_id,
                manuscript_key,
                q_res,
                expert_result=exp_res,
                initial_status='Awaiting Author',
            )
            tickets = t_store.list_tickets(project_id, manuscript_key=manuscript_key)
            chain = t_store.verify_ticket_audit_chain(project_id)
            return {
                'engine': 'ticket_workflow_v2.TicketWorkflowStoreV2.create_tickets_from_quality_and_experts',
                'tickets_generated': gen,
                'ticket_ids': [t['ticket_id'] for t in tickets],
                'total_tickets': len(tickets),
                'ticket_audit_chain_valid': bool(chain.get('valid', False)),
                'summary': (
                    f'同步工单 V2：本轮新建 {len(gen.get("created") or [])} 条、去重复用 {len(gen.get("reused") or [])} 条，'
                    f'项目当前追踪 {len(tickets)} 条工单（审计链有效={bool(chain.get("valid", False))}）。'
                ),
            }

        if step_id == STEP_4_READINESS_TRACE_V3:
            s1 = prior_outputs.get(STEP_1_QUALITY_V2) or {}
            s2 = prior_outputs.get(STEP_2_EXPERT_COLLAB_V2) or {}
            q_res = s1.get('quality_result') if isinstance(s1.get('quality_result'), dict) else None
            exp_res = s2.get('expert_result') if isinstance(s2.get('expert_result'), dict) else None
            t_store = TicketWorkflowStoreV2(self.paths['workspace_v2'])
            tickets = t_store.list_tickets(project_id, manuscript_key=manuscript_key)

            rev_impact: dict[str, Any] | None = None
            if isinstance(revised_document, dict) and isinstance(revised_document.get('manuscript'), dict):
                rev_impact = compute_scientific_revision_impact(
                    document,
                    revised_document,
                    tickets=tickets,
                    quality_report=q_res,
                    expert_result=exp_res,
                )

            readiness = evaluate_submission_readiness_v2(
                document=document,
                quality_report=q_res,
                tickets=tickets,
                discipline=str(s1.get('discipline') or discipline or 'general'),
                venue_template_id=venue_template_id,
                project_id=project_id,
                venue_db_path=self.path.parent / 'projects.sqlite3',
            )
            # Enforce epistemic boundary
            readiness['predicts_acceptance'] = False
            readiness['acceptance_probability'] = None

            trace = build_agent_trace_explorer(
                quality_result=q_res,
                expert_result=exp_res,
                tickets=tickets,
                ticket_store=t_store,
                project_id=project_id,
                manuscript_key=manuscript_key,
                revision_impact=rev_impact,
                readiness_result=readiness,
                task_goal=goal,
            )
            blockers = readiness.get('blockers') if isinstance(readiness.get('blockers'), list) else []
            return {
                'engine': 'research_innovations_v2.evaluate_submission_readiness_v2+agent_trace_observability_v3.build_agent_trace_explorer',
                'readiness': readiness,
                'revision_impact': rev_impact,
                'trace_summary': {
                    'schema': trace.get('schema'),
                    'task_steps_count': len(trace.get('task_decomposition') or []),
                    'dag_cycle_free': bool((trace.get('dag_dependencies') or {}).get('cycle_free', True)),
                    'honest_telemetry': trace.get('model_telemetry'),
                },
                'blocker_count': len(blockers),
                'summary': (
                    f'完成投稿就绪评估（阶段={readiness.get("readiness_stage", "n/a")}，阻断项={len(blockers)}，'
                    f'predicts_acceptance=False）与 Agent 轨迹 V3 归档。'
                ),
            }

        raise ValueError(f'未知任务步骤 step_id={step_id!r}。')

    def advance_or_execute_task(
        self,
        task_id: str,
        project_id: str,
        *,
        pause_after_step: str | int | None = None,
        simulate_interrupt_after_step: str | int | None = None,
        simulate_failure_at_step: str | int | None = None,
        actor: str = 'system',
        budget: dict[str, Any] | None = None,
        venue_template_id: str = 'generic_preprint_v1',
    ) -> dict[str, Any]:
        """Execute pending DAG steps through real LunHeng engines with per-step SQLite WAL checkpoints.

        - Already-checkpointed steps are NEVER re-executed (`duplicate_executions == 0`).
        - Stops at `awaiting_human` whenever `requires_human_confirmation=True` and human gate is reached.
        - Supports `pause_after_step` (`paused`), `simulate_interrupt_after_step` (`recoverable`),
          and `simulate_failure_at_step` (`failed`).
        """
        clean_pid = _require_project_id(project_id)
        clean_actor = _normalize_actor(actor)

        with self._lock:
            # Phase A: Load task & validate transition to `running`
            with self._connect() as conn:
                row = self._fetch_task_row_strict(conn, task_id, clean_pid)
                cur_status = str(row['status'])
                if cur_status in TERMINAL_TASK_STATES_V4:
                    raise InvalidTaskTransitionError(
                        f'任务 {task_id} 已处于终态 {cur_status!r}，不可继续执行。',
                        from_status=cur_status,
                        to_status='running',
                        allowed=(),
                    )
                plan_steps = _safe_json_loads(row['plan_steps_json'], [])
                checkpoints = self._load_checkpoints_locked(conn, task_id, clean_pid)
                requires_human = bool(row['requires_human_confirmation'])

                # If already sitting at the final human confirmation gate, NEVER bypass it!
                automated_step_ids = [s['step_id'] for s in plan_steps if not s.get('requires_human_gate')]
                all_auto_done = all(
                    sid in checkpoints and checkpoints[sid]['status'] == 'completed'
                    for sid in automated_step_ids
                )
                if cur_status == 'awaiting_human' and requires_human and all_auto_done:
                    return self._hydrate_task_locked(conn, row)

                if cur_status != 'running':
                    self._assert_legal_transition(cur_status, 'running')
                    ts_start = _utc_now()
                    conn.execute(
                        'UPDATE long_tasks_v4 SET status = ?, failure_detail = ?, updated_at = ? WHERE task_id = ? AND project_id = ?',
                        ('running', '', ts_start, task_id, clean_pid),
                    )
                    self._append_audit_locked(
                        conn,
                        task_id=task_id,
                        project_id=clean_pid,
                        action='start_or_resume_execution',
                        actor=clean_actor,
                        from_status=cur_status,
                        to_status='running',
                        note='进入真实引擎 DAG 分步执行（WAL 检查点已启用）',
                        created_at=ts_start,
                    )
                row = self._fetch_task_row_strict(conn, task_id, clean_pid)
                document = _safe_json_loads(row['document_json'], {})
                revised_doc = _safe_json_loads(row['revised_document_json'], None)
                manuscript_key = str(row['manuscript_key'])
                goal = str(row['goal'])
                discipline = str(row['discipline']) or None
                study_type = str(row['study_type']) or None
                experts_involved = _safe_json_loads(row['experts_involved_json'], {})
                evidence_sources = _safe_json_loads(row['evidence_sources_json'], [])
                risks = _safe_json_loads(row['risks_and_uncertainty_json'], {})
                recovery = _safe_json_loads(row['recovery_state_json'], {})
                step_counts: dict[str, int] = dict(recovery.get('step_execution_counts') or {})
                reused_steps: list[str] = list(recovery.get('reused_steps') or [])
                checkpoints = self._load_checkpoints_locked(conn, task_id, clean_pid)

            prior_outputs: dict[str, dict[str, Any]] = {
                sid: cp['output']
                for sid, cp in checkpoints.items()
                if cp['status'] == 'completed' and isinstance(cp.get('output'), dict)
            }
            completed_steps: list[str] = [
                s['step_id'] for s in plan_steps
                if s['step_id'] in checkpoints and checkpoints[s['step_id']]['status'] == 'completed'
            ]

            # Phase B: Execute topological DAG steps one by one, committing WAL checkpoint after each
            for idx_1, step in enumerate(plan_steps, start=1):
                sid = str(step['step_id'])

                # 1. Reuse WAL checkpoint if already completed (ZERO duplicate executions!)
                if sid in checkpoints and checkpoints[sid]['status'] == 'completed':
                    step['status'] = 'completed'
                    step['elapsed_ms'] = float(checkpoints[sid]['elapsed_ms'])
                    step['execution_count'] = max(1, int(step_counts.get(sid, 1)))
                    step_counts[sid] = step['execution_count']
                    if sid not in reused_steps:
                        reused_steps.append(sid)
                    continue

                # 2. Human confirmation gate -> MUST pause in `awaiting_human`!
                if step.get('requires_human_gate'):
                    step['status'] = 'awaiting_human'
                    pending_now = [s['step_id'] for s in plan_steps if s['step_id'] not in completed_steps]
                    recovery['resumable'] = True
                    recovery['reused_steps'] = reused_steps
                    recovery['step_execution_counts'] = step_counts
                    recovery['duplicate_executions'] = sum(max(0, c - 1) for c in step_counts.values())
                    recovery['last_interrupt_reason'] = 'awaiting_human_confirmation_gate'
                    ts_gate = _utc_now()
                    with self._connect() as conn:
                        self._assert_legal_transition('running', 'awaiting_human')
                        conn.execute(
                            """
                            UPDATE long_tasks_v4 SET
                                status = 'awaiting_human',
                                current_step = ?,
                                plan_steps_json = ?,
                                completed_steps_json = ?,
                                pending_steps_json = ?,
                                recovery_state_json = ?,
                                updated_at = ?
                            WHERE task_id = ? AND project_id = ?
                            """,
                            (
                                sid,
                                json.dumps(plan_steps, ensure_ascii=False),
                                json.dumps(completed_steps, ensure_ascii=False),
                                json.dumps(pending_now, ensure_ascii=False),
                                json.dumps(recovery, ensure_ascii=False),
                                ts_gate,
                                task_id,
                                clean_pid,
                            ),
                        )
                        self._append_audit_locked(
                            conn,
                            task_id=task_id,
                            project_id=clean_pid,
                            action='await_human_confirmation',
                            actor='system',
                            from_status='running',
                            to_status='awaiting_human',
                            step_id=sid,
                            note='全部自动引擎步骤已完成，进入人工终审确认门禁（模型永不可自动确认）',
                            payload={'completed_steps': completed_steps, 'requires_human_confirmation': True},
                            created_at=ts_gate,
                        )
                        row = self._fetch_task_row_strict(conn, task_id, clean_pid)
                        return self._hydrate_task_locked(conn, row)

                # 3. Simulated/Real step execution failure -> `failed`
                if _match_step_selector(simulate_failure_at_step, sid, idx_1):
                    err_msg = f'步骤 {sid} 执行遇到受控模拟异常（simulated_step_failure），已保留此前 WAL 检查点供恢复。'
                    step['status'] = 'failed'
                    pending_now = [s['step_id'] for s in plan_steps if s['step_id'] not in completed_steps]
                    recovery['resumable'] = True
                    recovery['reused_steps'] = reused_steps
                    recovery['step_execution_counts'] = step_counts
                    recovery['duplicate_executions'] = sum(max(0, c - 1) for c in step_counts.values())
                    recovery['last_interrupt_reason'] = f'failed_at:{sid}'
                    ts_fail = _utc_now()
                    with self._connect() as conn:
                        self._assert_legal_transition('running', 'failed')
                        conn.execute(
                            """
                            UPDATE long_tasks_v4 SET
                                status = 'failed',
                                current_step = ?,
                                plan_steps_json = ?,
                                completed_steps_json = ?,
                                pending_steps_json = ?,
                                recovery_state_json = ?,
                                failure_detail = ?,
                                updated_at = ?
                            WHERE task_id = ? AND project_id = ?
                            """,
                            (
                                sid,
                                json.dumps(plan_steps, ensure_ascii=False),
                                json.dumps(completed_steps, ensure_ascii=False),
                                json.dumps(pending_now, ensure_ascii=False),
                                json.dumps(recovery, ensure_ascii=False),
                                err_msg,
                                ts_fail,
                                task_id,
                                clean_pid,
                            ),
                        )
                        self._append_audit_locked(
                            conn,
                            task_id=task_id,
                            project_id=clean_pid,
                            action='step_failed',
                            actor='system',
                            from_status='running',
                            to_status='failed',
                            step_id=sid,
                            note=err_msg,
                            payload={'completed_steps': completed_steps},
                            created_at=ts_fail,
                        )
                        row = self._fetch_task_row_strict(conn, task_id, clean_pid)
                        return self._hydrate_task_locked(conn, row)

                # 4. Run REAL LunHeng engine for this step
                step['status'] = 'running'
                t0 = time.perf_counter()
                try:
                    out = self._run_real_step(
                        step_id=sid,
                        project_id=clean_pid,
                        manuscript_key=manuscript_key,
                        goal=goal,
                        document=document,
                        revised_document=revised_doc,
                        discipline=discipline,
                        study_type=study_type,
                        prior_outputs=prior_outputs,
                        budget=budget,
                        venue_template_id=venue_template_id,
                    )
                except Exception as exc:
                    err_msg = f'步骤 {sid} 真实执行失败：{type(exc).__name__}: {exc}'
                    step['status'] = 'failed'
                    pending_now = [s['step_id'] for s in plan_steps if s['step_id'] not in completed_steps]
                    recovery['resumable'] = len(completed_steps) > 0
                    recovery['reused_steps'] = reused_steps
                    recovery['step_execution_counts'] = step_counts
                    recovery['duplicate_executions'] = sum(max(0, c - 1) for c in step_counts.values())
                    recovery['last_interrupt_reason'] = f'exception_at:{sid}'
                    ts_exc = _utc_now()
                    with self._connect() as conn:
                        conn.execute(
                            """
                            UPDATE long_tasks_v4 SET
                                status = 'failed',
                                current_step = ?,
                                plan_steps_json = ?,
                                completed_steps_json = ?,
                                pending_steps_json = ?,
                                recovery_state_json = ?,
                                failure_detail = ?,
                                updated_at = ?
                            WHERE task_id = ? AND project_id = ?
                            """,
                            (
                                sid,
                                json.dumps(plan_steps, ensure_ascii=False),
                                json.dumps(completed_steps, ensure_ascii=False),
                                json.dumps(pending_now, ensure_ascii=False),
                                json.dumps(recovery, ensure_ascii=False),
                                err_msg,
                                ts_exc,
                                task_id,
                                clean_pid,
                            ),
                        )
                        self._append_audit_locked(
                            conn,
                            task_id=task_id,
                            project_id=clean_pid,
                            action='step_failed',
                            actor='system',
                            from_status='running',
                            to_status='failed',
                            step_id=sid,
                            note=err_msg,
                            created_at=ts_exc,
                        )
                        row = self._fetch_task_row_strict(conn, task_id, clean_pid)
                        return self._hydrate_task_locked(conn, row)

                elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                prior_outputs[sid] = out
                step['status'] = 'completed'
                step['elapsed_ms'] = elapsed_ms
                step_counts[sid] = int(step_counts.get(sid, 0)) + 1
                step['execution_count'] = step_counts[sid]
                if sid not in completed_steps:
                    completed_steps.append(sid)
                pending_now = [s['step_id'] for s in plan_steps if s['step_id'] not in completed_steps]
                next_step = pending_now[0] if pending_now else ''

                # Update structured task facets from real step outputs
                if sid == STEP_1_QUALITY_V2:
                    discipline = out.get('discipline') or discipline
                    study_type = out.get('study_type') or study_type
                    findings = out.get('findings') or []
                    risks['high_risk_count'] = int(out.get('high_risk_count', 0))
                    risks['quality_risks'] = [
                        {
                            'rule_id': f.get('rule_id', ''),
                            'title': f.get('title', ''),
                            'risk_level': f.get('risk_level', 'medium'),
                            'paragraph_id': f.get('paragraph_id', ''),
                        }
                        for f in findings[:20]
                    ]
                    for f in findings[:10]:
                        if f.get('paragraph_id') or f.get('verbatim_quote'):
                            evidence_sources.append({
                                'source_type': 'quality_v2_finding',
                                'rule_id': f.get('rule_id', ''),
                                'locator': f.get('paragraph_id', ''),
                                'quote_preview': str(f.get('verbatim_quote') or '')[:160],
                            })
                elif sid == STEP_2_EXPERT_COLLAB_V2:
                    experts_involved = out.get('experts_involved') or experts_involved
                    if experts_involved.get('independence_status') == 'independence_insufficiently_confirmed':
                        unk = '多专家同源/离线分析独立性未充分确认（独立性未充分确认），不可作为独立复现背书。'
                        if unk not in risks.setdefault('unknowns', []):
                            risks['unknowns'].append(unk)
                elif sid == STEP_3_TICKET_SYNC_V2:
                    evidence_sources.append({
                        'source_type': 'ticket_v2_sync',
                        'total_tickets': out.get('total_tickets', 0),
                        'ticket_ids': (out.get('ticket_ids') or [])[:20],
                        'ticket_audit_chain_valid': bool(out.get('ticket_audit_chain_valid', False)),
                    })
                elif sid == STEP_4_READINESS_TRACE_V3:
                    readiness = out.get('readiness') if isinstance(out.get('readiness'), dict) else {}
                    rev_imp = out.get('revision_impact') if isinstance(out.get('revision_impact'), dict) else None
                    risks['readiness_stage'] = readiness.get('readiness_stage', '')
                    risks['blocker_count'] = int(out.get('blocker_count', 0))
                    risks['predicts_acceptance'] = False
                    risks['acceptance_probability'] = None
                    if rev_imp is not None:
                        affected_cnt = len(rev_imp.get('changed_paragraphs') or [])
                        risks['revision_impact_invalidated'] = affected_cnt > 0
                        risks['revision_impact_summary'] = {
                            'changed_paragraphs': affected_cnt,
                            'affected_tickets': len(rev_imp.get('affected_tickets') or []),
                            'affected_evidence': len(rev_imp.get('affected_evidence') or []),
                        }

                risks['raw_data_verified'] = False
                risks['predicts_acceptance'] = False
                risks['acceptance_probability'] = None

                in_hash = _sha256_json({'task_id': task_id, 'step_id': sid, 'manuscript_key': manuscript_key})
                out_hash = _sha256_json(out)
                ts_step = _utc_now()

                # Commit SQLite WAL checkpoint immediately after each step!
                with self._connect() as conn:
                    cur = conn.execute(
                        """
                        INSERT INTO task_step_checkpoints_v4 (
                            task_id, project_id, step_id, engine, status,
                            execution_attempt, elapsed_ms, input_hash, output_hash, output_json, created_at
                        ) VALUES (?, ?, ?, ?, 'completed', ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            task_id,
                            clean_pid,
                            sid,
                            step['engine'],
                            step_counts[sid],
                            elapsed_ms,
                            in_hash,
                            out_hash,
                            json.dumps(out, ensure_ascii=False),
                            ts_step,
                        ),
                    )
                    cp_seq = int(cur.lastrowid)
                    recovery['checkpoint_seq'] = cp_seq
                    recovery['last_checkpoint_step'] = sid
                    recovery['reused_steps'] = reused_steps
                    recovery['step_execution_counts'] = step_counts
                    recovery['duplicate_executions'] = sum(max(0, c - 1) for c in step_counts.values())
                    recovery['resumable'] = len(pending_now) > 0
                    recovery['wal_journal_mode'] = self._wal_mode

                    conn.execute(
                        """
                        UPDATE long_tasks_v4 SET
                            discipline = ?,
                            study_type = ?,
                            current_step = ?,
                            plan_steps_json = ?,
                            completed_steps_json = ?,
                            pending_steps_json = ?,
                            experts_involved_json = ?,
                            evidence_sources_json = ?,
                            risks_and_uncertainty_json = ?,
                            recovery_state_json = ?,
                            last_executed_at = ?,
                            updated_at = ?
                        WHERE task_id = ? AND project_id = ?
                        """,
                        (
                            str(discipline or ''),
                            str(study_type or ''),
                            next_step,
                            json.dumps(plan_steps, ensure_ascii=False),
                            json.dumps(completed_steps, ensure_ascii=False),
                            json.dumps(pending_now, ensure_ascii=False),
                            json.dumps(experts_involved, ensure_ascii=False),
                            json.dumps(evidence_sources, ensure_ascii=False),
                            json.dumps(risks, ensure_ascii=False),
                            json.dumps(recovery, ensure_ascii=False),
                            ts_step,
                            ts_step,
                            task_id,
                            clean_pid,
                        ),
                    )
                    self._append_audit_locked(
                        conn,
                        task_id=task_id,
                        project_id=clean_pid,
                        action='step_completed',
                        actor='system',
                        from_status='running',
                        to_status='running',
                        step_id=sid,
                        note=str(out.get('summary') or f'步骤 {sid} 执行完成并写入 WAL 检查点 #{cp_seq}'),
                        payload={'checkpoint_seq': cp_seq, 'elapsed_ms': elapsed_ms, 'output_hash': out_hash},
                        created_at=ts_step,
                    )

                    # 5. Check controlled pause after this step -> `paused`
                    if _match_step_selector(pause_after_step, sid, idx_1):
                        self._assert_legal_transition('running', 'paused')
                        recovery['resumable'] = True
                        recovery['last_interrupt_reason'] = f'paused_after:{sid}'
                        ts_p = _utc_now()
                        conn.execute(
                            'UPDATE long_tasks_v4 SET status = ?, recovery_state_json = ?, updated_at = ? WHERE task_id = ? AND project_id = ?',
                            ('paused', json.dumps(recovery, ensure_ascii=False), ts_p, task_id, clean_pid),
                        )
                        self._append_audit_locked(
                            conn,
                            task_id=task_id,
                            project_id=clean_pid,
                            action='pause',
                            actor=clean_actor,
                            from_status='running',
                            to_status='paused',
                            step_id=sid,
                            note=f'在步骤 {sid} WAL 检查点 #{cp_seq} 后受控暂停',
                            payload={'checkpoint_seq': cp_seq},
                            created_at=ts_p,
                        )
                        row = self._fetch_task_row_strict(conn, task_id, clean_pid)
                        return self._hydrate_task_locked(conn, row)

                    # 6. Check simulated crash/interrupt right after WAL commit -> `recoverable`
                    if _match_step_selector(simulate_interrupt_after_step, sid, idx_1):
                        self._assert_legal_transition('running', 'recoverable')
                        recovery['resumable'] = True
                        recovery['last_interrupt_reason'] = f'simulated_interrupt_after:{sid}'
                        ts_int = _utc_now()
                        conn.execute(
                            'UPDATE long_tasks_v4 SET status = ?, recovery_state_json = ?, updated_at = ? WHERE task_id = ? AND project_id = ?',
                            ('recoverable', json.dumps(recovery, ensure_ascii=False), ts_int, task_id, clean_pid),
                        )
                        self._append_audit_locked(
                            conn,
                            task_id=task_id,
                            project_id=clean_pid,
                            action='interrupt_recoverable',
                            actor='system',
                            from_status='running',
                            to_status='recoverable',
                            step_id=sid,
                            note=f'模拟进程中断于步骤 {sid} 之后；WAL 检查点 #{cp_seq} 完好，支持零重复恢复',
                            payload={'checkpoint_seq': cp_seq, 'completed_steps': completed_steps},
                            created_at=ts_int,
                        )
                        row = self._fetch_task_row_strict(conn, task_id, clean_pid)
                        return self._hydrate_task_locked(conn, row)

            # All steps finished without a human gate (only when requires_human_confirmation=False)
            ts_done = _utc_now()
            recovery['resumable'] = False
            recovery['reused_steps'] = reused_steps
            recovery['step_execution_counts'] = step_counts
            recovery['duplicate_executions'] = sum(max(0, c - 1) for c in step_counts.values())
            with self._connect() as conn:
                self._assert_legal_transition('running', 'completed')
                conn.execute(
                    """
                    UPDATE long_tasks_v4 SET
                        status = 'completed',
                        current_step = '',
                        plan_steps_json = ?,
                        completed_steps_json = ?,
                        pending_steps_json = '[]',
                        recovery_state_json = ?,
                        updated_at = ?
                    WHERE task_id = ? AND project_id = ?
                    """,
                    (
                        json.dumps(plan_steps, ensure_ascii=False),
                        json.dumps(completed_steps, ensure_ascii=False),
                        json.dumps(recovery, ensure_ascii=False),
                        ts_done,
                        task_id,
                        clean_pid,
                    ),
                )
                self._append_audit_locked(
                    conn,
                    task_id=task_id,
                    project_id=clean_pid,
                    action='complete',
                    actor=clean_actor,
                    from_status='running',
                    to_status='completed',
                    note='非人工门禁任务已完成全部 DAG 步骤',
                    payload={'completed_steps': completed_steps},
                    created_at=ts_done,
                )
                row = self._fetch_task_row_strict(conn, task_id, clean_pid)
                return self._hydrate_task_locked(conn, row)

    # -----------------------------------------------------------------------
    # 4. Resume, Pause & Cancel Task (Hard Authority Gate + Zero-Duplicate Recovery)
    # -----------------------------------------------------------------------

    def resume_task(
        self,
        task_id: str,
        project_id: str,
        *,
        actor: str = 'author',
        human_approved: bool = False,
        confirmation_note: str = '',
        pause_after_step: str | int | None = None,
        simulate_interrupt_after_step: str | int | None = None,
        budget: dict[str, Any] | None = None,
        venue_template_id: str = 'generic_preprint_v1',
    ) -> dict[str, Any]:
        """Recover a `paused`, `recoverable`, `failed`, or `awaiting_human` task.

        HARD AUTHORITY GATE:
          - Model/Agent/System NEVER approves or completes a human confirmation gate:
            raises `TaskAuthorityError` (subclass of `PermissionError`, HTTP 403).
          - Only `actor == 'author'` with `human_approved == True` can complete
            `step_5_human_confirmation_gate` and enter `completed`.
          - All previously checkpointed WAL steps are reused with `duplicate_executions == 0`.
        """
        clean_pid = _require_project_id(project_id)
        clean_actor = _normalize_actor(actor)

        # HARD GATE #1: Non-author can NEVER submit human_approved=True
        if human_approved and clean_actor != 'author':
            raise TaskAuthorityError(
                f'硬性权限门禁（HTTP 403）：角色 {clean_actor!r} 严禁代替人类作者批准/确认长任务，'
                '仅 actor="author" 可执行人工确认签核。',
                actor=clean_actor,
                action='human_approve_task',
                code='model_cannot_confirm_task',
            )

        with self._lock:
            with self._connect() as conn:
                row = self._fetch_task_row_strict(conn, task_id, clean_pid)
                cur_status = str(row['status'])
                if cur_status in TERMINAL_TASK_STATES_V4:
                    raise InvalidTaskTransitionError(
                        f'任务 {task_id} 已处于终态 {cur_status!r}，无法恢复。',
                        from_status=cur_status,
                        to_status='running',
                        allowed=(),
                    )
                plan_steps = _safe_json_loads(row['plan_steps_json'], [])
                checkpoints = self._load_checkpoints_locked(conn, task_id, clean_pid)
                requires_human = bool(row['requires_human_confirmation'])

                automated_step_ids = [s['step_id'] for s in plan_steps if not s.get('requires_human_gate')]
                all_auto_done = all(
                    sid in checkpoints and checkpoints[sid]['status'] == 'completed'
                    for sid in automated_step_ids
                )

                # HARD GATE #2: Model/agent/system cannot resume/bypass an awaiting_human task
                if cur_status == 'awaiting_human' and clean_actor in NON_CONFIRMING_ACTORS_V4:
                    raise TaskAuthorityError(
                        f'硬性权限门禁（HTTP 403）：角色 {clean_actor!r} 严禁越过等待人工确认（awaiting_human）门禁。',
                        actor=clean_actor,
                        action='bypass_awaiting_human',
                        code='model_cannot_confirm_task',
                    )

                # Case A: Task is waiting at final human confirmation gate
                if cur_status == 'awaiting_human' and all_auto_done and requires_human:
                    if clean_actor != 'author':
                        raise TaskAuthorityError(
                            f'硬性权限门禁（HTTP 403）：仅 actor="author" 可签核终审门禁，已拒绝 {clean_actor!r}。',
                            actor=clean_actor,
                            action='complete_human_gate',
                            code='model_cannot_confirm_task',
                        )
                    if not human_approved:
                        raise HumanConfirmationRequiredError(
                            '任务正等待人类作者终审确认，必须显式传入 human_approved=True 方可流转至已完成（completed）。',
                            task_id=task_id,
                        )
                    return self._complete_human_gate_locked(
                        conn,
                        row,
                        confirmation_note=confirmation_note,
                    )

                # Case B: Task in `failed` -> mark recoverable first for audit clarity
                if cur_status == 'failed':
                    self._assert_legal_transition('failed', 'recoverable')
                    ts_rec = _utc_now()
                    conn.execute(
                        'UPDATE long_tasks_v4 SET status = ?, updated_at = ? WHERE task_id = ? AND project_id = ?',
                        ('recoverable', ts_rec, task_id, clean_pid),
                    )
                    self._append_audit_locked(
                        conn,
                        task_id=task_id,
                        project_id=clean_pid,
                        action='mark_recoverable',
                        actor=clean_actor,
                        from_status='failed',
                        to_status='recoverable',
                        note='从失败状态基于已有 WAL 检查点切入可恢复状态',
                        created_at=ts_rec,
                    )

            # Execute remaining uncompleted automated steps (reusing WAL checkpoints!)
            result = self.advance_or_execute_task(
                task_id,
                clean_pid,
                pause_after_step=pause_after_step,
                simulate_interrupt_after_step=simulate_interrupt_after_step,
                actor=clean_actor,
                budget=budget,
                venue_template_id=venue_template_id,
            )

            # If execution stopped at awaiting_human AND explicit author approval was passed, finalize now
            if result['status'] == 'awaiting_human' and clean_actor == 'author' and human_approved:
                with self._connect() as conn:
                    row = self._fetch_task_row_strict(conn, task_id, clean_pid)
                    result = self._complete_human_gate_locked(
                        conn,
                        row,
                        confirmation_note=confirmation_note,
                    )
            return result

    def _complete_human_gate_locked(
        self,
        conn: sqlite3.Connection,
        row: sqlite3.Row,
        *,
        confirmation_note: str = '',
    ) -> dict[str, Any]:
        task_id = str(row['task_id'])
        clean_pid = str(row['project_id'])
        self._assert_legal_transition(str(row['status']), 'completed')

        plan_steps = _safe_json_loads(row['plan_steps_json'], [])
        completed_steps = _safe_json_loads(row['completed_steps_json'], [])
        recovery = _safe_json_loads(row['recovery_state_json'], {})
        step_counts = dict(recovery.get('step_execution_counts') or {})
        ts = _utc_now()

        gate_step_id = STEP_5_HUMAN_GATE
        for st in plan_steps:
            if st.get('requires_human_gate'):
                gate_step_id = str(st['step_id'])
                st['status'] = 'completed'
                step_counts[gate_step_id] = int(step_counts.get(gate_step_id, 0)) + 1
                st['execution_count'] = step_counts[gate_step_id]
        if gate_step_id not in completed_steps:
            completed_steps.append(gate_step_id)

        gate_out = {
            'engine': 'human_author_confirmation_gate',
            'confirmed_by': 'author',
            'confirmed_at': ts,
            'note': str(confirmation_note or '人类作者已复核证据、不确定性与工单，确认任务闭环。'),
            'summary': '人类作者已完成终审确认与责任签核。',
        }
        cur = conn.execute(
            """
            INSERT OR IGNORE INTO task_step_checkpoints_v4 (
                task_id, project_id, step_id, engine, status,
                execution_attempt, elapsed_ms, input_hash, output_hash, output_json, created_at
            ) VALUES (?, ?, ?, 'human_author_confirmation_gate', 'completed', 1, 0.0, ?, ?, ?, ?)
            """,
            (
                task_id,
                clean_pid,
                gate_step_id,
                _sha256_json({'task_id': task_id, 'step_id': gate_step_id}),
                _sha256_json(gate_out),
                json.dumps(gate_out, ensure_ascii=False),
                ts,
            ),
        )
        if cur.lastrowid:
            recovery['checkpoint_seq'] = int(cur.lastrowid)
        recovery['last_checkpoint_step'] = gate_step_id
        recovery['resumable'] = False
        recovery['step_execution_counts'] = step_counts
        recovery['duplicate_executions'] = sum(max(0, c - 1) for c in step_counts.values())
        recovery['last_interrupt_reason'] = ''

        note_text = str(confirmation_note or '人类作者显式批准并完成终审确认').strip()
        conn.execute(
            """
            UPDATE long_tasks_v4 SET
                status = 'completed',
                current_step = '',
                plan_steps_json = ?,
                completed_steps_json = ?,
                pending_steps_json = '[]',
                recovery_state_json = ?,
                human_confirmed = 1,
                human_confirmed_by = 'author',
                human_confirmed_at = ?,
                human_confirmation_note = ?,
                last_executed_at = ?,
                updated_at = ?
            WHERE task_id = ? AND project_id = ?
            """,
            (
                json.dumps(plan_steps, ensure_ascii=False),
                json.dumps(completed_steps, ensure_ascii=False),
                json.dumps(recovery, ensure_ascii=False),
                ts,
                note_text,
                ts,
                ts,
                task_id,
                clean_pid,
            ),
        )
        self._append_audit_locked(
            conn,
            task_id=task_id,
            project_id=clean_pid,
            action='human_confirm_complete',
            actor='author',
            from_status=str(row['status']),
            to_status='completed',
            step_id=gate_step_id,
            note=note_text,
            payload={'human_approved': True, 'duplicate_executions': recovery['duplicate_executions']},
            created_at=ts,
        )
        updated = self._fetch_task_row_strict(conn, task_id, clean_pid)
        return self._hydrate_task_locked(conn, updated)

    def pause_task(
        self,
        task_id: str,
        project_id: str,
        *,
        actor: str = 'author',
        reason: str = '',
    ) -> dict[str, Any]:
        clean_pid = _require_project_id(project_id)
        clean_actor = _normalize_actor(actor)
        with self._lock, self._connect() as conn:
            row = self._fetch_task_row_strict(conn, task_id, clean_pid)
            cur_status = str(row['status'])
            if cur_status == 'paused':
                return self._hydrate_task_locked(conn, row)
            self._assert_legal_transition(cur_status, 'paused')
            recovery = _safe_json_loads(row['recovery_state_json'], {})
            recovery['resumable'] = True
            recovery['last_interrupt_reason'] = str(reason or 'manual_pause')
            ts = _utc_now()
            conn.execute(
                'UPDATE long_tasks_v4 SET status = ?, recovery_state_json = ?, updated_at = ? WHERE task_id = ? AND project_id = ?',
                ('paused', json.dumps(recovery, ensure_ascii=False), ts, task_id, clean_pid),
            )
            self._append_audit_locked(
                conn,
                task_id=task_id,
                project_id=clean_pid,
                action='pause',
                actor=clean_actor,
                from_status=cur_status,
                to_status='paused',
                note=str(reason or '手动暂停长任务'),
                created_at=ts,
            )
            updated = self._fetch_task_row_strict(conn, task_id, clean_pid)
            return self._hydrate_task_locked(conn, updated)

    def cancel_task(
        self,
        task_id: str,
        project_id: str,
        actor: str = 'author',
        reason: str = '',
    ) -> dict[str, Any]:
        clean_pid = _require_project_id(project_id)
        clean_actor = _normalize_actor(actor)
        with self._lock, self._connect() as conn:
            row = self._fetch_task_row_strict(conn, task_id, clean_pid)
            cur_status = str(row['status'])
            self._assert_legal_transition(cur_status, 'cancelled')
            recovery = _safe_json_loads(row['recovery_state_json'], {})
            recovery['resumable'] = False
            recovery['last_interrupt_reason'] = str(reason or 'cancelled')
            ts = _utc_now()
            clean_reason = str(reason or '任务已由用户取消').strip()
            conn.execute(
                """
                UPDATE long_tasks_v4 SET
                    status = 'cancelled',
                    current_step = '',
                    cancel_reason = ?,
                    recovery_state_json = ?,
                    updated_at = ?
                WHERE task_id = ? AND project_id = ?
                """,
                (clean_reason, json.dumps(recovery, ensure_ascii=False), ts, task_id, clean_pid),
            )
            self._append_audit_locked(
                conn,
                task_id=task_id,
                project_id=clean_pid,
                action='cancel',
                actor=clean_actor,
                from_status=cur_status,
                to_status='cancelled',
                note=clean_reason,
                created_at=ts,
            )
            updated = self._fetch_task_row_strict(conn, task_id, clean_pid)
            return self._hydrate_task_locked(conn, updated)

    def record_task_revision_impact(
        self,
        task_id: str,
        project_id: str,
        revised_document: dict[str, Any],
        *,
        run_targeted_recheck: bool = False,
        actor: str = 'author',
    ) -> dict[str, Any]:
        """Compute real `compute_scientific_revision_impact` against the task's original document,
        marking evidence invalidated until a targeted recheck completes.
        """
        from prototype.quality_rules import QualityRuleStore
        from prototype.research_innovations_v2 import compute_scientific_revision_impact
        from prototype.scientific_quality_v2 import recheck_scientific_quality_v2
        from prototype.ticket_workflow_v2 import TicketWorkflowStoreV2

        clean_pid = _require_project_id(project_id)
        clean_actor = _normalize_actor(actor)
        if not isinstance(revised_document, dict) or not isinstance(revised_document.get('manuscript'), dict):
            raise ValueError('revised_document 必须包含有效的 manuscript 对象。')

        with self._lock:
            with self._connect() as conn:
                row = self._fetch_task_row_strict(conn, task_id, clean_pid)
                orig_doc = _safe_json_loads(row['document_json'], {})
                checkpoints = self._load_checkpoints_locked(conn, task_id, clean_pid)
                manuscript_key = str(row['manuscript_key'])
                cur_status = str(row['status'])
                risks = _safe_json_loads(row['risks_and_uncertainty_json'], {})
                metadata = _safe_json_loads(row['metadata_json'], {})

            q_out = (checkpoints.get(STEP_1_QUALITY_V2) or {}).get('output') or {}
            e_out = (checkpoints.get(STEP_2_EXPERT_COLLAB_V2) or {}).get('output') or {}
            q_res = q_out.get('quality_result') if isinstance(q_out, dict) else None
            e_res = e_out.get('expert_result') if isinstance(e_out, dict) else None
            tickets = TicketWorkflowStoreV2(self.paths['workspace_v2']).list_tickets(clean_pid, manuscript_key=manuscript_key)

            impact = compute_scientific_revision_impact(
                orig_doc,
                revised_document,
                tickets=tickets,
                quality_report=q_res,
                expert_result=e_res,
            )
            changed_pids = [
                str(p.get('paragraph_id'))
                for p in (impact.get('changed_paragraphs') or [])
                if isinstance(p, dict) and p.get('paragraph_id')
            ]
            recheck_res: dict[str, Any] | None = None
            if run_targeted_recheck and isinstance(q_res, dict):
                recheck_res = recheck_scientific_quality_v2(
                    q_res,
                    revised_document,
                    changed_paragraph_ids=changed_pids,
                    rule_store=QualityRuleStore(self.paths['quality_rules']),
                    project_id=clean_pid,
                )

            invalidated = bool(changed_pids) and (recheck_res is None)
            risks['revision_impact_invalidated'] = invalidated
            risks['revision_impact_summary'] = {
                'changed_paragraphs': changed_pids,
                'affected_tickets': len(impact.get('affected_tickets') or []),
                'affected_evidence': len(impact.get('affected_evidence') or []),
                'rechecked': recheck_res is not None,
            }
            metadata['latest_revision_impact'] = {
                'changed_paragraphs': changed_pids,
                'affected_tickets': impact.get('affected_tickets') or [],
                'affected_evidence': impact.get('affected_evidence') or [],
                'rechecked': recheck_res is not None,
                'recorded_at': _utc_now(),
            }
            ts = _utc_now()
            with self._connect() as conn:
                conn.execute(
                    """
                    UPDATE long_tasks_v4 SET
                        revised_document_json = ?,
                        risks_and_uncertainty_json = ?,
                        metadata_json = ?,
                        updated_at = ?
                    WHERE task_id = ? AND project_id = ?
                    """,
                    (
                        json.dumps(revised_document, ensure_ascii=False),
                        json.dumps(risks, ensure_ascii=False),
                        json.dumps(metadata, ensure_ascii=False),
                        ts,
                        task_id,
                        clean_pid,
                    ),
                )
                self._append_audit_locked(
                    conn,
                    task_id=task_id,
                    project_id=clean_pid,
                    action='revision_impact_recorded',
                    actor=clean_actor,
                    from_status=cur_status,
                    to_status=cur_status,
                    note=f'检测到 {len(changed_pids)} 个修订段落，证据失效待复核={invalidated}',
                    payload={'changed_paragraphs': changed_pids, 'rechecked': recheck_res is not None},
                    created_at=ts,
                )
                updated = self._fetch_task_row_strict(conn, task_id, clean_pid)
                task_view = self._hydrate_task_locked(conn, updated)
            return {
                'schema': SCHEMA_LONG_TASK_CENTER_V4,
                'task': task_view,
                'revision_impact': impact,
                'recheck_result': recheck_res,
                'evidence_invalidated': invalidated,
            }

    # -----------------------------------------------------------------------
    # 5. SHA-256 Hash-Chained Audit Verification
    # -----------------------------------------------------------------------

    def get_task_audit_log(self, task_id: str, project_id: str) -> list[dict[str, Any]]:
        clean_pid = _require_project_id(project_id)
        with self._lock, self._connect() as conn:
            self._fetch_task_row_strict(conn, task_id, clean_pid)
            return self._load_audit_entries_locked(conn, task_id, clean_pid)

    def verify_task_audit_chain(self, project_id: str | None = None) -> dict[str, Any]:
        """Verify append-only SHA-256 hash chain across `task_audit_log_v4`."""
        with self._lock, self._connect() as conn:
            if project_id is not None:
                clean_pid = _require_project_id(project_id)
                rows = conn.execute(
                    'SELECT * FROM task_audit_log_v4 WHERE project_id = ? ORDER BY seq ASC',
                    (clean_pid,),
                ).fetchall()
            else:
                rows = conn.execute(
                    'SELECT * FROM task_audit_log_v4 ORDER BY seq ASC'
                ).fetchall()

        expected_prev_by_project: dict[str, str] = {}
        head_hashes: dict[str, str] = {}
        broken_entries: list[dict[str, Any]] = []

        for r in rows:
            pid = str(r['project_id'])
            expected_prev = expected_prev_by_project.get(pid, '0' * 64)
            actual_prev = str(r['prev_hash'])
            recomputed = _sha256_json({
                'audit_id': r['audit_id'],
                'task_id': r['task_id'],
                'project_id': pid,
                'action': r['action'],
                'actor': r['actor'],
                'from_status': r['from_status'],
                'to_status': r['to_status'],
                'step_id': r['step_id'],
                'note': r['note'],
                'payload_json': r['payload_json'],
                'created_at': r['created_at'],
                'prev_hash': actual_prev,
            })
            actual_hash = str(r['entry_hash'])
            if actual_prev != expected_prev or actual_hash != recomputed:
                broken_entries.append({
                    'seq': int(r['seq']),
                    'audit_id': r['audit_id'],
                    'task_id': r['task_id'],
                    'project_id': pid,
                    'prev_hash_match': actual_prev == expected_prev,
                    'entry_hash_match': actual_hash == recomputed,
                    'expected_prev_hash': expected_prev,
                    'actual_prev_hash': actual_prev,
                    'expected_entry_hash': recomputed,
                    'actual_entry_hash': actual_hash,
                })
            expected_prev_by_project[pid] = actual_hash
            head_hashes[pid] = actual_hash

        single_head = (
            head_hashes.get(str(project_id).strip(), '0' * 64)
            if project_id is not None
            else (list(head_hashes.values())[-1] if head_hashes else '0' * 64)
        )
        return {
            'schema': SCHEMA_TASK_AUDIT_CHAIN_V4,
            'valid': len(broken_entries) == 0,
            'checked': len(rows),
            'broken_entries': broken_entries,
            'projects_checked': sorted(head_hashes.keys()),
            'head_hashes': head_hashes,
            'head_hash': single_head,
        }

    # -----------------------------------------------------------------------
    # 6. Proactive State-Driven Follow-ups (100% Real SQLite DB State Only)
    # -----------------------------------------------------------------------

    def compute_proactive_followups(
        self,
        project_id: str,
        *,
        manuscript_key: str | None = None,
        revision_impact: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Compute 100% REAL proactive follow-up reminders strictly from actual SQLite DB state:
          1. Pending author tickets (`Awaiting Author` / `Unresolved` / `Disputed`)
          2. Tasks in `awaiting_human` waiting for explicit human author confirmation
          3. Evidence invalidated after revision or un-rechecked revision impacts
          4. Unresolved quality blockers before submission
          5. `paused` / `recoverable` interrupted tasks ready for zero-duplicate resume
        """
        from prototype.research_innovations_v2 import ResearchDecisionMemoryStore
        from prototype.ticket_workflow_v2 import TicketWorkflowStoreV2

        clean_pid = _require_project_id(project_id)
        now = _utc_now()
        followups: list[dict[str, Any]] = []

        # Read real SQLite state strictly scoped to `project_id`
        ticket_store = TicketWorkflowStoreV2(self.paths['workspace_v2'])
        tickets = ticket_store.list_tickets(clean_pid, manuscript_key=manuscript_key or None)
        mem_store = ResearchDecisionMemoryStore(self.paths['workspace_v2'])
        mem_records = mem_store.query_project_memory(clean_pid, limit=200)
        mem_summary = mem_store.summarize_project_memory(clean_pid)
        tasks = self.list_tasks(clean_pid, manuscript_key=manuscript_key or None, limit=100)

        ticket_by_id = {t['ticket_id']: t for t in tickets}

        # Category 1: Pending author tickets (Awaiting Author / Unresolved / Disputed)
        for tk in tickets:
            st = str(tk.get('status') or '')
            has_dispute = bool(
                st == 'Counter Review'
                or len(tk.get('counter_evidence') or []) > 0
                or any(
                    isinstance(op, dict) and str(op.get('stance') or op.get('adjudication_status') or '').lower() in ('disputed', 'disputed_preserved', 'counter', 'oppose')
                    for op in (tk.get('expert_opinions') or [])
                )
            )
            if st in ('Awaiting Author', 'Unresolved') or (has_dispute and st not in ('Resolved', 'Rejected with Evidence', 'Deferred')):
                effective_label = 'Disputed' if (has_dispute and st not in ('Awaiting Author', 'Unresolved')) else st
                if has_dispute and st in ('Awaiting Author', 'Unresolved'):
                    effective_label = f'{st} / Disputed'
                followups.append({
                    'followup_id': f'fup_tkt_{tk["ticket_id"]}',
                    'category': 'pending_author_tickets',
                    'priority': 'critical' if tk.get('risk_level') == 'critical' else ('high' if tk.get('risk_level') == 'high' or has_dispute else 'medium'),
                    'title': f'待作者处理工单：{tk.get("title", tk["ticket_id"])}',
                    'reason': f'工单处于 {effective_label} 状态（风险等级={tk.get("risk_level", "medium")}，段落={tk.get("paragraph_id") or "未指定"}），须由人类作者修订或附证据裁决。',
                    'target_type': 'ticket',
                    'target_id': tk['ticket_id'],
                    'project_id': clean_pid,
                    'current_status': effective_label,
                    'recommended_action': '审阅原文证据与反方意见，提交实质修订后执行定向复核，或附反证驳回。',
                    'source_db': self.paths['workspace_v2'].name,
                    'updated_at': tk.get('updated_at', now),
                })

        # Category 2: Tasks in `awaiting_human` waiting for author confirmation
        for t in tasks:
            if t['status'] == 'awaiting_human':
                followups.append({
                    'followup_id': f'fup_human_{t["task_id"]}',
                    'category': 'tasks_awaiting_human',
                    'priority': 'high',
                    'title': f'长任务等待人类作者终审确认：{t["goal"][:60]}',
                    'reason': f'任务 {t["task_id"]} 已完成 {len(t["completed_steps"])} 步自动核查，正停留在 {t["current_step"] or STEP_5_HUMAN_GATE}，模型严禁自动确认。',
                    'target_type': 'long_task',
                    'target_id': t['task_id'],
                    'project_id': clean_pid,
                    'current_status': 'awaiting_human',
                    'recommended_action': '作者核查质量风险、专家分歧与未知项后，显式调用 resume_task(actor="author", human_approved=True) 完成签核。',
                    'source_db': self.paths['long_tasks'].name,
                    'updated_at': t.get('updated_at', now),
                })

        # Category 3: Evidence invalidated after revision or un-rechecked revision impacts
        seen_rev_targets: set[str] = set()
        for tk in tickets:
            st = str(tk.get('status') or '')
            rc = tk.get('recheck_result') if isinstance(tk.get('recheck_result'), dict) else None
            rc_failed = rc is not None and (rc.get('passed') is False or rc.get('evidence_verified') is False)
            if st == 'Revision Submitted' or (rc_failed and st not in ('Resolved', 'Rejected with Evidence')):
                seen_rev_targets.add(tk['ticket_id'])
                followups.append({
                    'followup_id': f'fup_rev_tkt_{tk["ticket_id"]}',
                    'category': 'revision_impact_unrechecked',
                    'priority': 'high',
                    'title': f'修订后尚未完成定向复核：{tk.get("title", tk["ticket_id"])}',
                    'reason': '已提交稿件修订或上次复核未通过证据核验，相关结论与证据链需重新定向验证。',
                    'target_type': 'ticket',
                    'target_id': tk['ticket_id'],
                    'project_id': clean_pid,
                    'current_status': st,
                    'recommended_action': '运行 Scientific Revision Impact Graph 与定向质量复核（recheck_scientific_quality_v2）。',
                    'source_db': self.paths['workspace_v2'].name,
                    'updated_at': tk.get('updated_at', now),
                })

        for t in tasks:
            risks = t.get('risks_and_uncertainty') if isinstance(t.get('risks_and_uncertainty'), dict) else {}
            if risks.get('revision_impact_invalidated'):
                rev_sum = risks.get('revision_impact_summary') if isinstance(risks.get('revision_impact_summary'), dict) else {}
                followups.append({
                    'followup_id': f'fup_rev_task_{t["task_id"]}',
                    'category': 'revision_impact_unrechecked',
                    'priority': 'high',
                    'title': f'修订导致既有证据失效待复核（任务 {t["task_id"]}）',
                    'reason': f'稿件修订影响了 {rev_sum.get("changed_paragraphs", "相关")} 段落与关联证据/工单，尚未执行定向复核闭环。',
                    'target_type': 'long_task',
                    'target_id': t['task_id'],
                    'project_id': clean_pid,
                    'current_status': t['status'],
                    'recommended_action': '执行 record_task_revision_impact(..., run_targeted_recheck=True) 或工作台定向复核。',
                    'source_db': self.paths['long_tasks'].name,
                    'updated_at': t.get('updated_at', now),
                })

        for mr in mem_records:
            if mr.get('overturned_prior_judgment'):
                mtid = str(mr.get('ticket_id') or '')
                linked_tk = ticket_by_id.get(mtid)
                if mtid and mtid not in seen_rev_targets and (linked_tk is None or linked_tk.get('status') != 'Resolved'):
                    seen_rev_targets.add(mtid)
                    followups.append({
                        'followup_id': f'fup_rev_mem_{mr["memory_id"]}',
                        'category': 'revision_impact_unrechecked',
                        'priority': 'medium',
                        'title': f'复核推翻既往判断，证据链待更新（{mtid}）',
                        'reason': f'项目决策记忆 {mr["memory_id"]} 记录了复核推翻既往判断（overturned_prior_judgment=True），关联工单尚未解决。',
                        'target_type': 'decision_memory',
                        'target_id': mr['memory_id'],
                        'project_id': clean_pid,
                        'current_status': linked_tk.get('status') if linked_tk else 'overturned_on_recheck',
                        'recommended_action': '核对修订后正文与最新定向复核回执。',
                        'source_db': self.paths['workspace_v2'].name,
                        'updated_at': mr.get('created_at', now),
                    })

        if isinstance(revision_impact, dict) and (revision_impact.get('changed_paragraphs') or revision_impact.get('affected_evidence')):
            followups.append({
                'followup_id': f'fup_rev_live_{_sha256_json(revision_impact.get("changed_paragraphs") or [])[:10]}',
                'category': 'revision_impact_unrechecked',
                'priority': 'high',
                'title': f'检测到未复核的科学修订影响（{len(revision_impact.get("changed_paragraphs") or [])} 个变更段落）',
                'reason': f'受影响工单 {len(revision_impact.get("affected_tickets") or [])} 条，受影响证据 {len(revision_impact.get("affected_evidence") or [])} 项。',
                'target_type': 'revision_impact',
                'target_id': 'live_revision_impact',
                'project_id': clean_pid,
                'current_status': 'unrechecked',
                'recommended_action': '按 minimal_recheck_plan 执行定向复核。',
                'source_db': 'live_revision_diff',
                'updated_at': now,
            })

        # Category 4: Unresolved quality blockers before submission
        blocker_ticket_ids: set[str] = set()
        for tk in tickets:
            if tk.get('risk_level') in ('critical', 'high') and tk.get('status') not in ('Resolved', 'Rejected with Evidence'):
                blocker_ticket_ids.add(tk['ticket_id'])
                followups.append({
                    'followup_id': f'fup_blk_tkt_{tk["ticket_id"]}',
                    'category': 'unresolved_quality_blockers',
                    'priority': 'critical' if tk.get('risk_level') == 'critical' else 'high',
                    'title': f'投稿前未解决高风险质量阻断项：{tk.get("title", tk["ticket_id"])}',
                    'reason': f'高风险工单 {tk["ticket_id"]}（规则={", ".join(tk.get("triggered_rules") or []) or "未标注"}）仍处于 {tk.get("status")}，构成投稿前阻断项。',
                    'target_type': 'ticket',
                    'target_id': tk['ticket_id'],
                    'project_id': clean_pid,
                    'current_status': tk.get('status', ''),
                    'recommended_action': '在投稿前完成实质修订并通过定向复核，或由作者附充分反证说明理由。',
                    'source_db': self.paths['workspace_v2'].name,
                    'updated_at': tk.get('updated_at', now),
                })

        for t in tasks:
            risks = t.get('risks_and_uncertainty') if isinstance(t.get('risks_and_uncertainty'), dict) else {}
            if t['status'] not in ('cancelled',) and int(risks.get('blocker_count', 0)) > 0 and not blocker_ticket_ids:
                followups.append({
                    'followup_id': f'fup_blk_task_{t["task_id"]}',
                    'category': 'unresolved_quality_blockers',
                    'priority': 'high',
                    'title': f'投稿就绪清单存在 {int(risks.get("blocker_count", 0))} 项阻断问题',
                    'reason': f'任务 {t["task_id"]} 的真实投稿就绪评估（阶段={risks.get("readiness_stage", "n/a")}）检出未清除阻断项。',
                    'target_type': 'long_task',
                    'target_id': t['task_id'],
                    'project_id': clean_pid,
                    'current_status': t['status'],
                    'recommended_action': '逐项核对投稿就绪阻断项并完成修订闭环（predicts_acceptance=False）。',
                    'source_db': self.paths['long_tasks'].name,
                    'updated_at': t.get('updated_at', now),
                })

        # Category 5: `paused` / `recoverable` (or resumable `failed`) interrupted tasks ready to resume
        for t in tasks:
            rec_state = t.get('recovery_state') if isinstance(t.get('recovery_state'), dict) else {}
            if t['status'] in ('paused', 'recoverable') or (t['status'] == 'failed' and rec_state.get('resumable')):
                followups.append({
                    'followup_id': f'fup_res_{t["task_id"]}',
                    'category': 'interrupted_tasks_resumable',
                    'priority': 'high' if t['status'] == 'recoverable' else 'medium',
                    'title': f'可恢复/暂停的长任务待继续：{t["goal"][:60]}',
                    'reason': (
                        f'任务 {t["task_id"]} 当前状态为 {t["status"]}（{t["status_label_zh"]}），'
                        f'已持久化 {len(t["completed_steps"])} 个 WAL 检查点（checkpoint_seq={rec_state.get("checkpoint_seq", 0)}），'
                        '恢复时零重复执行已完成步骤。'
                    ),
                    'target_type': 'long_task',
                    'target_id': t['task_id'],
                    'project_id': clean_pid,
                    'current_status': t['status'],
                    'recommended_action': f'调用 resume_task({t["task_id"]!r}, {clean_pid!r}) 从 WAL 检查点继续执行。',
                    'source_db': self.paths['long_tasks'].name,
                    'updated_at': t.get('updated_at', now),
                })

        prio_rank = {'critical': 0, 'high': 1, 'medium': 2, 'low': 3}
        followups.sort(key=lambda x: (prio_rank.get(x['priority'], 9), x['category'], x['followup_id']))
        by_category = Counter(f['category'] for f in followups)

        return {
            'schema': SCHEMA_PROACTIVE_FOLLOWUPS_V4,
            'project_id': clean_pid,
            'manuscript_key': manuscript_key or '',
            'generated_at': now,
            'total_followups': len(followups),
            'counts_by_category': {
                'pending_author_tickets': by_category.get('pending_author_tickets', 0),
                'tasks_awaiting_human': by_category.get('tasks_awaiting_human', 0),
                'revision_impact_unrechecked': by_category.get('revision_impact_unrechecked', 0),
                'unresolved_quality_blockers': by_category.get('unresolved_quality_blockers', 0),
                'interrupted_tasks_resumable': by_category.get('interrupted_tasks_resumable', 0),
            },
            'followups': followups,
            'db_state_snapshot': {
                'tickets_inspected': len(tickets),
                'tasks_inspected': len(tasks),
                'decision_memory_records': mem_summary.get('total_records', 0),
                'overturned_judgments': mem_summary.get('overturned_prior_judgment_count', 0),
            },
            'honesty_flags': {
                'derived_from_real_db_state_only': True,
                'fake_background_tasks': False,
                'unauthorized_outbound_messages': False,
                'auto_author_confirmation': False,
            },
        }

    # -----------------------------------------------------------------------
    # 7. Governed Experience Sedimentation & Author-Only Rollback
    # -----------------------------------------------------------------------

    def register_project_candidate_rule(
        self,
        project_id: str,
        rule: dict[str, Any],
        *,
        origin: str = 'model_proposed',
        proposer: str = 'model',
        notes: str = '',
    ) -> dict[str, Any]:
        """Submit a project-scoped candidate rule into `QualityRuleStore` (NEVER auto-active)
        and bind its ownership to `project_id` inside `v8_long_tasks.sqlite3`.
        """
        from prototype.quality_rules import QualityRuleStore

        clean_pid = _require_project_id(project_id)
        rule_copy = copy.deepcopy(rule) if isinstance(rule, dict) else {}
        rule_copy['project_id'] = clean_pid
        tagged_notes = f'[project_id={clean_pid}] {notes}'.strip()

        q_store = QualityRuleStore(self.paths['quality_rules'])
        cand = q_store.submit_candidate_rule(
            rule_copy,
            origin=origin,
            proposer=proposer,
            notes=tagged_notes,
        )
        now = _utc_now()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO experience_candidate_bindings_v4
                    (candidate_id, project_id, rule_id, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (cand['candidate_id'], clean_pid, cand['rule_id'], now),
            )
            conn.execute(
                """
                INSERT INTO experience_governance_log_v4 (
                    gov_id, project_id, target_type, target_id, action, actor, reason,
                    previous_state_json, new_state_json, ab_regression_status,
                    external_training_allowed, cross_project_sharing_allowed, created_at
                ) VALUES (?, ?, 'candidate_rule', ?, 'register_candidate', ?, ?, '{}', ?, 'not_run', 0, 0, ?)
                """,
                (
                    'egov_' + uuid4().hex[:14],
                    clean_pid,
                    cand['candidate_id'],
                    str(proposer or origin),
                    tagged_notes,
                    json.dumps({'status': cand['status'], 'enabled': False, 'rule_id': cand['rule_id']}, ensure_ascii=False),
                    now,
                ),
            )
        return cand

    def _load_rollback_states_locked(self, conn: sqlite3.Connection, project_id: str) -> dict[tuple[str, str], dict[str, Any]]:
        rows = conn.execute(
            'SELECT * FROM experience_item_state_v4 WHERE project_id = ?',
            (project_id,),
        ).fetchall()
        return {
            (str(r['target_type']), str(r['target_id'])): {
                'rolled_back': bool(r['rolled_back']),
                'rolled_back_at': str(r['rolled_back_at']),
                'rolled_back_by': str(r['rolled_back_by']),
                'rollback_reason': str(r['rollback_reason']),
                'previous_version': str(r['previous_version']),
            }
            for r in rows
        }

    def _load_candidate_bindings_locked(self, conn: sqlite3.Connection) -> dict[str, str]:
        rows = conn.execute('SELECT candidate_id, project_id FROM experience_candidate_bindings_v4').fetchall()
        return {str(r['candidate_id']): str(r['project_id']) for r in rows}

    def get_governed_experience_overview(
        self,
        project_id: str,
        *,
        discipline: str | None = None,
        include_unscoped_candidates: bool = True,
    ) -> dict[str, Any]:
        """Unify project-isolated `ResearchDecisionMemoryStore` records and `QualityRuleStore`
        candidate/promoted rules with full governance provenance, A/B regression gate status,
        rollback state, and strict privacy/production invariants.
        """
        from prototype.quality_rules import QualityRuleStore
        from prototype.research_innovations_v2 import ResearchDecisionMemoryStore

        clean_pid = _require_project_id(project_id)
        mem_store = ResearchDecisionMemoryStore(self.paths['workspace_v2'])
        q_store = QualityRuleStore(self.paths['quality_rules'])

        mem_records = mem_store.query_project_memory(clean_pid, limit=500)
        mem_summary = mem_store.summarize_project_memory(clean_pid)
        all_candidates = q_store.list_candidates(discipline=discipline or None)
        prod_rules = q_store.list_rules(discipline=discipline or None)
        prod_by_id = {r['rule_id']: r for r in prod_rules}

        with self._lock, self._connect() as conn:
            rb_states = self._load_rollback_states_locked(conn, clean_pid)
            cand_bindings = self._load_candidate_bindings_locked(conn)
            gov_rows = conn.execute(
                'SELECT * FROM experience_governance_log_v4 WHERE project_id = ? ORDER BY created_at DESC LIMIT 100',
                (clean_pid,),
            ).fetchall()

        unified_records: list[dict[str, Any]] = []

        # 1. Project-isolated Decision Memory records
        for rec in mem_records:
            mid = str(rec['memory_id'])
            rb = rb_states.get(('decision_memory', mid), {})
            rolled_back = bool(rb.get('rolled_back', False))
            rids = rec.get('rule_ids') or []
            primary_rule = prod_by_id.get(rids[0]) if rids else None
            eff = str(rec.get('rule_effectiveness') or 'context_dependent')
            conf_label = (
                'author_validated' if eff == 'validated_useful' else
                ('author_flagged_false_positive' if eff == 'false_positive' else 'context_dependent')
            )
            unified_records.append({
                'record_id': mid,
                'record_type': 'decision_memory',
                'project_id': clean_pid,
                'provenance': {
                    'source': 'research_decision_memory_v2',
                    'ticket_id': rec.get('ticket_id', ''),
                    'issue_fingerprint': rec.get('issue_fingerprint', ''),
                    'author_action': rec.get('author_action', ''),
                    'adopted_evidence_count': len(rec.get('adopted_evidence') or []),
                    'rationale': rec.get('rationale', ''),
                },
                'confidence_or_effectiveness': {
                    'rule_effectiveness': eff,
                    'confidence_label': conf_label,
                    'overturned_prior_judgment': bool(rec.get('overturned_prior_judgment', False)),
                },
                'applicability_scope': {
                    'scope': 'project_only',
                    'project_id': clean_pid,
                    'rule_ids': list(rids),
                },
                'rule_id': rids[0] if rids else '',
                'rule_version': str(primary_rule.get('version')) if primary_rule else 'project_memory_v1',
                'human_approval_status': 'rolled_back' if rolled_back else 'author_recorded',
                'in_production': False,
                'rollback_action': {
                    'supported': True,
                    'rolled_back': rolled_back,
                    'rolled_back_at': rb.get('rolled_back_at', ''),
                    'rolled_back_by': rb.get('rolled_back_by', ''),
                    'rollback_reason': rb.get('rollback_reason', ''),
                    'action_name': 'rollback_experience_or_rule_v4',
                },
                'ab_regression_gate': {
                    'required': False,
                    'status': 'project_local_only',
                    'passed': None,
                    'enters_production': False,
                    'unapproved_cannot_enter_production': True,
                },
                'external_training_allowed': False,
                'cross_project_sharing_allowed': False,
                'created_at': rec.get('created_at', ''),
            })

        # 2. QualityRuleStore Candidate Rules (strict project binding isolation!)
        unapproved_in_prod = 0
        for cand in all_candidates:
            cid = str(cand['candidate_id'])
            bound_pid = cand_bindings.get(cid) or _extract_candidate_project_tag(cand)
            if bound_pid is not None and bound_pid != clean_pid:
                # Strict cross-project isolation: never leak another project's candidate!
                continue
            if bound_pid is None and not include_unscoped_candidates:
                continue

            rid = str(cand['rule_id'])
            prod_r = prod_by_id.get(rid)
            reg_rep = cand.get('regression_report') if isinstance(cand.get('regression_report'), dict) else {}
            reg_passed = bool(cand.get('regression_passed', False))
            rb = rb_states.get(('candidate_rule', cid), {}) or rb_states.get(('quality_rule', rid), {})
            rolled_back = bool(rb.get('rolled_back', False))

            in_prod = bool(
                prod_r is not None
                and prod_r.get('enabled')
                and prod_r.get('status') == 'active'
                and prod_r.get('version') == cand.get('version')
                and cand.get('status') == 'approved'
                and not rolled_back
            )
            if cand.get('status') != 'approved' and prod_r is not None and prod_r.get('enabled') and prod_r.get('version') == cand.get('version'):
                unapproved_in_prod += 1

            approval_status = (
                'rolled_back' if rolled_back else
                ('approved_by_author' if cand.get('status') == 'approved' else
                 ('rejected_by_author' if cand.get('status') == 'rejected' else 'awaiting_human_approval'))
            )
            ab_status = (
                'passed' if reg_passed else
                ('failed' if bool(reg_rep) else 'not_run')
            )
            unified_records.append({
                'record_id': cid,
                'record_type': 'candidate_rule',
                'project_id': bound_pid or clean_pid,
                'provenance': {
                    'source': 'quality_rule_candidates',
                    'origin': cand.get('origin', 'model_proposed'),
                    'proposer': cand.get('proposer', ''),
                    'source_basis': (cand.get('rule') or {}).get('source_basis', ''),
                    'notes': cand.get('notes', ''),
                },
                'confidence_or_effectiveness': {
                    'regression_passed': reg_passed,
                    'passed_test_cases': int(reg_rep.get('passed_test_cases', 0)),
                    'total_test_cases': int(reg_rep.get('total_test_cases', 0)),
                    'blocking_conflict_count': int(reg_rep.get('blocking_conflict_count', 0)),
                },
                'applicability_scope': {
                    'scope': 'project_bound_candidate' if bound_pid else 'workspace_staged_candidate',
                    'project_id': bound_pid or clean_pid,
                    'discipline': cand.get('discipline', ''),
                    'applicable_study_types': list((cand.get('rule') or {}).get('applicable_study_types') or []),
                },
                'rule_id': rid,
                'rule_version': str(cand.get('version') or ''),
                'human_approval_status': approval_status,
                'reviewed_by': cand.get('reviewed_by', ''),
                'in_production': in_prod,
                'rollback_action': {
                    'supported': True,
                    'rolled_back': rolled_back,
                    'rolled_back_at': rb.get('rolled_back_at', ''),
                    'rolled_back_by': rb.get('rolled_back_by', ''),
                    'rollback_reason': rb.get('rollback_reason', ''),
                    'action_name': 'rollback_experience_or_rule_v4',
                },
                'ab_regression_gate': {
                    'required': True,
                    'status': ab_status,
                    'passed': reg_passed,
                    'auto_activated': False,
                    'enters_production': in_prod,
                    'unapproved_cannot_enter_production': True,
                },
                'external_training_allowed': False,
                'cross_project_sharing_allowed': False,
                'created_at': cand.get('created_at', ''),
            })

        governance_log = [
            {
                'gov_id': r['gov_id'],
                'project_id': r['project_id'],
                'target_type': r['target_type'],
                'target_id': r['target_id'],
                'action': r['action'],
                'actor': r['actor'],
                'reason': r['reason'],
                'previous_state': _safe_json_loads(r['previous_state_json'], {}),
                'new_state': _safe_json_loads(r['new_state_json'], {}),
                'ab_regression_status': r['ab_regression_status'],
                'external_training_allowed': False,
                'cross_project_sharing_allowed': False,
                'created_at': r['created_at'],
            }
            for r in gov_rows
        ]

        return {
            'schema': SCHEMA_GOVERNED_EXPERIENCE_V4,
            'project_id': clean_pid,
            'total_records': len(unified_records),
            'decision_memory_count': sum(1 for r in unified_records if r['record_type'] == 'decision_memory'),
            'candidate_rule_count': sum(1 for r in unified_records if r['record_type'] == 'candidate_rule'),
            'rolled_back_count': sum(1 for r in unified_records if r['rollback_action']['rolled_back']),
            'unapproved_in_production_count': unapproved_in_prod,
            'records': unified_records,
            'decision_memory_summary': mem_summary,
            'governance_log': governance_log,
            'governance_invariants': {
                'external_training_allowed': False,
                'cross_project_sharing_allowed': False,
                'unapproved_cannot_enter_production': True,
                'project_isolated': True,
                'author_only_approval_and_rollback': True,
            },
            'governance_notice': EXPERIENCE_GOVERNANCE_NOTICE_V4,
        }

    def rollback_experience_or_rule(
        self,
        project_id: str,
        target_type: str,
        target_id: str,
        *,
        actor: str = 'author',
        reason: str = '',
    ) -> dict[str, Any]:
        """Execute an auditable, project-isolated, author-only rollback of a decision memory
        record, candidate rule, or active production quality rule.
        """
        from prototype.quality_rules import QualityRuleStore
        from prototype.research_innovations_v2 import ResearchDecisionMemoryStore

        clean_pid = _require_project_id(project_id)
        clean_actor = _normalize_actor(actor)
        if clean_actor != 'author':
            raise TaskAuthorityError(
                f'硬性权限门禁（HTTP 403）：仅人类作者（actor="author"）可执行经验/规则回滚，已拒绝 {clean_actor!r}。',
                actor=clean_actor,
                action='rollback_experience_or_rule',
                code='author_only_rollback',
            )

        ttype = str(target_type or '').strip().lower()
        if ttype not in ('decision_memory', 'candidate_rule', 'quality_rule'):
            raise ValueError("target_type 仅支持 'decision_memory'、'candidate_rule' 或 'quality_rule'。")
        tid = str(target_id or '').strip()
        if not tid:
            raise ValueError('target_id 不能为空。')

        clean_reason = str(reason or '人类作者主动回滚该条经验/规则').strip()
        now = _utc_now()
        prev_state: dict[str, Any] = {}
        new_state: dict[str, Any] = {}
        prev_version = ''
        ab_status = 'project_local_only'

        if ttype == 'decision_memory':
            mem_store = ResearchDecisionMemoryStore(self.paths['workspace_v2'])
            records = mem_store.query_project_memory(clean_pid, limit=1000)
            target_rec = next((r for r in records if r['memory_id'] == tid), None)
            if target_rec is None:
                raise KeyError(f'在项目 {clean_pid!r} 中未找到决策记忆 {tid!r}（严格跨项目隔离）。')
            prev_state = {
                'memory_id': tid,
                'author_action': target_rec['author_action'],
                'rule_effectiveness': target_rec['rule_effectiveness'],
                'rolled_back': False,
            }
            new_state = {
                'memory_id': tid,
                'human_approval_status': 'rolled_back',
                'rolled_back': True,
                'rolled_back_by': 'author',
                'reason': clean_reason,
            }
            prev_version = 'project_memory_v1'

        elif ttype == 'candidate_rule':
            q_store = QualityRuleStore(self.paths['quality_rules'])
            cand = q_store.get_candidate(tid)
            if cand is None:
                raise KeyError(f'未找到候选规则 {tid!r}。')
            with self._lock, self._connect() as conn:
                bindings = self._load_candidate_bindings_locked(conn)
            bound_pid = bindings.get(cand['candidate_id']) or _extract_candidate_project_tag(cand)
            if bound_pid is not None and bound_pid != clean_pid:
                raise KeyError(f'候选规则 {tid!r} 不属于项目 {clean_pid!r}（严格跨项目隔离）。')

            prev_version = str(cand.get('version') or '')
            ab_status = 'passed' if cand.get('regression_passed') else 'not_passed'
            prev_state = {
                'candidate_id': cand['candidate_id'],
                'rule_id': cand['rule_id'],
                'version': prev_version,
                'candidate_status': cand['status'],
            }
            if cand['status'] == 'approved':
                prod_r = q_store.get_rule(cand['rule_id'])
                if prod_r is not None and prod_r.get('enabled'):
                    disabled = q_store.set_rule_enabled(
                        cand['rule_id'],
                        False,
                        actor='author',
                        reason=f'Rollback candidate {cand["candidate_id"]}: {clean_reason}',
                    )
                    new_state = {
                        'candidate_id': cand['candidate_id'],
                        'rule_id': cand['rule_id'],
                        'production_rule_enabled': bool(disabled.get('enabled', False)),
                        'production_rule_status': disabled.get('status', 'disabled'),
                        'rolled_back': True,
                    }
                else:
                    new_state = {
                        'candidate_id': cand['candidate_id'],
                        'rule_id': cand['rule_id'],
                        'production_rule_enabled': False,
                        'rolled_back': True,
                    }
            elif cand['status'] == 'candidate':
                rej = q_store.reject_candidate_rule(
                    cand['candidate_id'],
                    reviewer='author',
                    reason=f'Rollback/reject candidate: {clean_reason}',
                )
                new_state = {
                    'candidate_id': cand['candidate_id'],
                    'rule_id': cand['rule_id'],
                    'candidate_status': rej.get('status', 'rejected'),
                    'production_rule_enabled': False,
                    'rolled_back': True,
                }
            else:
                new_state = {
                    'candidate_id': cand['candidate_id'],
                    'rule_id': cand['rule_id'],
                    'candidate_status': cand['status'],
                    'production_rule_enabled': False,
                    'rolled_back': True,
                }
            tid = cand['candidate_id']

        else:  # quality_rule
            q_store = QualityRuleStore(self.paths['quality_rules'])
            rule = q_store.get_rule(tid)
            if rule is None:
                raise KeyError(f'未找到生产规则 {tid!r}。')
            versions = q_store.list_rule_versions(tid)
            prev_version = str(rule.get('version') or '')
            ab_status = 'production_rule_disabled'
            prev_state = {
                'rule_id': tid,
                'version': prev_version,
                'status': rule.get('status'),
                'enabled': bool(rule.get('enabled', False)),
                'version_history_count': len(versions),
            }
            disabled = q_store.set_rule_enabled(
                tid,
                False,
                actor='author',
                reason=f'Author rollback ({clean_pid}): {clean_reason}',
            )
            new_state = {
                'rule_id': tid,
                'version': disabled.get('version'),
                'status': disabled.get('status'),
                'enabled': bool(disabled.get('enabled', False)),
                'rolled_back': True,
            }

        gov_id = 'egov_' + uuid4().hex[:14]
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO experience_item_state_v4 (
                    project_id, target_type, target_id, rolled_back,
                    rolled_back_at, rolled_back_by, rollback_reason, previous_version, updated_at
                ) VALUES (?, ?, ?, 1, ?, 'author', ?, ?, ?)
                ON CONFLICT(project_id, target_type, target_id) DO UPDATE SET
                    rolled_back = 1,
                    rolled_back_at = excluded.rolled_back_at,
                    rolled_back_by = 'author',
                    rollback_reason = excluded.rollback_reason,
                    previous_version = excluded.previous_version,
                    updated_at = excluded.updated_at
                """,
                (clean_pid, ttype, tid, now, clean_reason, prev_version, now),
            )
            conn.execute(
                """
                INSERT INTO experience_governance_log_v4 (
                    gov_id, project_id, target_type, target_id, action, actor, reason,
                    previous_state_json, new_state_json, ab_regression_status,
                    external_training_allowed, cross_project_sharing_allowed, created_at
                ) VALUES (?, ?, ?, ?, 'rollback', 'author', ?, ?, ?, ?, 0, 0, ?)
                """,
                (
                    gov_id,
                    clean_pid,
                    ttype,
                    tid,
                    clean_reason,
                    json.dumps(prev_state, ensure_ascii=False),
                    json.dumps(new_state, ensure_ascii=False),
                    ab_status,
                    now,
                ),
            )

        return {
            'schema': SCHEMA_GOVERNED_EXPERIENCE_V4,
            'gov_id': gov_id,
            'project_id': clean_pid,
            'target_type': ttype,
            'target_id': tid,
            'rolled_back': True,
            'actor': 'author',
            'reason': clean_reason,
            'previous_state': prev_state,
            'new_state': new_state,
            'rolled_back_at': now,
            'governance_invariants': {
                'external_training_allowed': False,
                'cross_project_sharing_allowed': False,
                'unapproved_cannot_enter_production': True,
            },
        }


# ---------------------------------------------------------------------------
# Clean Top-Level Module Functions (for Coordinator HTTP / CLI / UI Wiring)
# ---------------------------------------------------------------------------

def _make_store(
    *,
    storage_dir: Path | str | None = None,
    task_db_path: Path | str | None = None,
) -> LongTaskCenterStoreV4:
    return LongTaskCenterStoreV4(db_path=task_db_path, storage_dir=storage_dir)


def create_and_plan_task(
    project_id: str,
    goal: str,
    document: dict[str, Any],
    discipline: str | None = None,
    *,
    study_type: str | None = None,
    manuscript_key: str = '',
    revised_document: dict[str, Any] | None = None,
    requires_human_confirmation: bool = True,
    initial_status: str = 'paused',
    actor: str = 'author',
    metadata: dict[str, Any] | None = None,
    storage_dir: Path | str | None = None,
    task_db_path: Path | str | None = None,
) -> dict[str, Any]:
    return _make_store(storage_dir=storage_dir, task_db_path=task_db_path).create_and_plan_task(
        project_id,
        goal,
        document,
        discipline=discipline,
        study_type=study_type,
        manuscript_key=manuscript_key,
        revised_document=revised_document,
        requires_human_confirmation=requires_human_confirmation,
        initial_status=initial_status,
        actor=actor,
        metadata=metadata,
    )


def advance_or_execute_task(
    task_id: str,
    project_id: str,
    *,
    pause_after_step: str | int | None = None,
    simulate_interrupt_after_step: str | int | None = None,
    simulate_failure_at_step: str | int | None = None,
    actor: str = 'system',
    budget: dict[str, Any] | None = None,
    venue_template_id: str = 'generic_preprint_v1',
    storage_dir: Path | str | None = None,
    task_db_path: Path | str | None = None,
) -> dict[str, Any]:
    return _make_store(storage_dir=storage_dir, task_db_path=task_db_path).advance_or_execute_task(
        task_id,
        project_id,
        pause_after_step=pause_after_step,
        simulate_interrupt_after_step=simulate_interrupt_after_step,
        simulate_failure_at_step=simulate_failure_at_step,
        actor=actor,
        budget=budget,
        venue_template_id=venue_template_id,
    )


def resume_task(
    task_id: str,
    project_id: str,
    *,
    actor: str = 'author',
    human_approved: bool = False,
    confirmation_note: str = '',
    pause_after_step: str | int | None = None,
    simulate_interrupt_after_step: str | int | None = None,
    budget: dict[str, Any] | None = None,
    venue_template_id: str = 'generic_preprint_v1',
    storage_dir: Path | str | None = None,
    task_db_path: Path | str | None = None,
) -> dict[str, Any]:
    return _make_store(storage_dir=storage_dir, task_db_path=task_db_path).resume_task(
        task_id,
        project_id,
        actor=actor,
        human_approved=human_approved,
        confirmation_note=confirmation_note,
        pause_after_step=pause_after_step,
        simulate_interrupt_after_step=simulate_interrupt_after_step,
        budget=budget,
        venue_template_id=venue_template_id,
    )


def pause_task(
    task_id: str,
    project_id: str,
    *,
    actor: str = 'author',
    reason: str = '',
    storage_dir: Path | str | None = None,
    task_db_path: Path | str | None = None,
) -> dict[str, Any]:
    return _make_store(storage_dir=storage_dir, task_db_path=task_db_path).pause_task(
        task_id,
        project_id,
        actor=actor,
        reason=reason,
    )


def cancel_task(
    task_id: str,
    project_id: str,
    actor: str = 'author',
    reason: str = '',
    *,
    storage_dir: Path | str | None = None,
    task_db_path: Path | str | None = None,
) -> dict[str, Any]:
    return _make_store(storage_dir=storage_dir, task_db_path=task_db_path).cancel_task(
        task_id,
        project_id,
        actor=actor,
        reason=reason,
    )


def get_task_v4(
    task_id: str,
    project_id: str,
    *,
    include_step_outputs: bool = False,
    storage_dir: Path | str | None = None,
    task_db_path: Path | str | None = None,
) -> dict[str, Any]:
    return _make_store(storage_dir=storage_dir, task_db_path=task_db_path).get_task(
        task_id,
        project_id,
        include_step_outputs=include_step_outputs,
    )


def list_tasks_v4(
    project_id: str,
    *,
    status: str | None = None,
    manuscript_key: str | None = None,
    limit: int = 50,
    storage_dir: Path | str | None = None,
    task_db_path: Path | str | None = None,
) -> list[dict[str, Any]]:
    return _make_store(storage_dir=storage_dir, task_db_path=task_db_path).list_tasks(
        project_id,
        status=status,
        manuscript_key=manuscript_key,
        limit=limit,
    )


def record_task_revision_impact_v4(
    task_id: str,
    project_id: str,
    revised_document: dict[str, Any],
    *,
    run_targeted_recheck: bool = False,
    actor: str = 'author',
    storage_dir: Path | str | None = None,
    task_db_path: Path | str | None = None,
) -> dict[str, Any]:
    return _make_store(storage_dir=storage_dir, task_db_path=task_db_path).record_task_revision_impact(
        task_id,
        project_id,
        revised_document,
        run_targeted_recheck=run_targeted_recheck,
        actor=actor,
    )


def verify_task_audit_chain(
    project_id: str | None = None,
    *,
    storage_dir: Path | str | None = None,
    task_db_path: Path | str | None = None,
) -> dict[str, Any]:
    return _make_store(storage_dir=storage_dir, task_db_path=task_db_path).verify_task_audit_chain(project_id)


def compute_proactive_followups_v4(
    project_id: str,
    *,
    manuscript_key: str | None = None,
    revision_impact: dict[str, Any] | None = None,
    storage_dir: Path | str | None = None,
    task_db_path: Path | str | None = None,
) -> dict[str, Any]:
    return _make_store(storage_dir=storage_dir, task_db_path=task_db_path).compute_proactive_followups(
        project_id,
        manuscript_key=manuscript_key,
        revision_impact=revision_impact,
    )


def get_governed_experience_overview_v4(
    project_id: str,
    *,
    discipline: str | None = None,
    include_unscoped_candidates: bool = True,
    storage_dir: Path | str | None = None,
    task_db_path: Path | str | None = None,
) -> dict[str, Any]:
    return _make_store(storage_dir=storage_dir, task_db_path=task_db_path).get_governed_experience_overview(
        project_id,
        discipline=discipline,
        include_unscoped_candidates=include_unscoped_candidates,
    )


def rollback_experience_or_rule_v4(
    project_id: str,
    target_type: str,
    target_id: str,
    *,
    actor: str = 'author',
    reason: str = '',
    storage_dir: Path | str | None = None,
    task_db_path: Path | str | None = None,
) -> dict[str, Any]:
    return _make_store(storage_dir=storage_dir, task_db_path=task_db_path).rollback_experience_or_rule(
        project_id,
        target_type,
        target_id,
        actor=actor,
        reason=reason,
    )


def register_project_candidate_rule_v4(
    project_id: str,
    rule: dict[str, Any],
    *,
    origin: str = 'model_proposed',
    proposer: str = 'model',
    notes: str = '',
    storage_dir: Path | str | None = None,
    task_db_path: Path | str | None = None,
) -> dict[str, Any]:
    return _make_store(storage_dir=storage_dir, task_db_path=task_db_path).register_project_candidate_rule(
        project_id,
        rule,
        origin=origin,
        proposer=proposer,
        notes=notes,
    )


__all__ = [
    'ALLOWED_TASK_TRANSITIONS_V4',
    'DEFAULT_LONG_TASK_DB_PATH',
    'EXPERIENCE_GOVERNANCE_NOTICE_V4',
    'HumanConfirmationRequiredError',
    'InvalidTaskTransitionError',
    'LongTaskCenterStoreV4',
    'NON_CONFIRMING_ACTORS_V4',
    'RESUMABLE_TASK_STATES_V4',
    'SCHEMA_GOVERNED_EXPERIENCE_V4',
    'SCHEMA_LONG_TASK_CENTER_V4',
    'SCHEMA_PROACTIVE_FOLLOWUPS_V4',
    'SCHEMA_TASK_AUDIT_CHAIN_V4',
    'STEP_1_QUALITY_V2',
    'STEP_2_EXPERT_COLLAB_V2',
    'STEP_3_TICKET_SYNC_V2',
    'STEP_4_READINESS_TRACE_V3',
    'STEP_5_HUMAN_GATE',
    'TASK_HONESTY_NOTICE_V4',
    'TASK_STATES_V4',
    'TASK_STATE_LABELS_ZH',
    'TERMINAL_TASK_STATES_V4',
    'TaskAuthorityError',
    'VALID_TASK_ACTORS_V4',
    'advance_or_execute_task',
    'cancel_task',
    'compute_proactive_followups_v4',
    'create_and_plan_task',
    'get_governed_experience_overview_v4',
    'get_task_v4',
    'list_tasks_v4',
    'pause_task',
    'record_task_revision_impact_v4',
    'register_project_candidate_rule_v4',
    'resume_task',
    'rollback_experience_or_rule_v4',
    'verify_task_audit_chain',
]
