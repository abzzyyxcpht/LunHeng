# Copyright (c) 2026 LunHeng. Apache-2.0.
"""V6 Autonomous Agent Orchestrator: Dynamic Replanner, HITL Gates & Budget Ledger.

Extends and reuses the V5 SQLite WAL database (`agent_tasks.sqlite3`) and real V5
tool runners from `prototype.task_planner` while adding V6 capabilities:
  1. Persistent SQLite WAL table `v6_agent_runs` with idempotency keys, project
     scoping (`project_id`), budget limits, measured usage telemetry, dynamic replan
     history, Human-in-the-Loop checkpoints, and chronological audit traces.
  2. Capability-driven DAG planning & Kahn's cycle-validated execution powered by
     `prototype.tool_registry.ToolCapabilityRegistry` (12 real registered tools).
  3. Dynamic mid-run replanning based on REAL tool outputs (e.g., splicing
     `evidence_intelligence` + `human_confirmation_gate` when `deterministic_audit`
     discovers confirmed conflicts; cleanly marking missing-precondition steps as
     `skipped_precondition` without crashing or retrying).
  4. Strict Human-in-the-Loop (HITL) approval checkpoints for sensitive actions
     (`close_finding_proposal`, `approve_evolution`, `confirm_evidence_sufficiency`,
     `finalize_author_report`, `external_side_effect`).
  5. Hard budget enforcement (`max_wall_s`, `max_tool_calls`, `max_model_calls`,
     `max_retries`, `max_concurrency`) checked before every step, plus controlled
     fault injection (`inject_failure_step`) and zero-recomputation recovery.

Epistemic invariants:
  - NEVER auto-closes deterministic findings.
  - NEVER fabricates token counts (`tokens_reported=None` in offline 0-model mode)
    or fake percentage progress.
  - Explicitly labels pre-run estimates as `预估值` and keeps measured usage separate.
"""
from __future__ import annotations

from contextlib import contextmanager
import copy
from datetime import datetime, timezone
import hashlib
import importlib
import inspect
import json
from pathlib import Path
import re
import sqlite3
import time
from typing import Any
from uuid import uuid4

from prototype import consistency_network as _preload_consistency_network  # noqa: F401
from prototype.engine import digest, review as run_deterministic_review, validate_input
from prototype.task_planner import (
    DEFAULT_TASK_DB_PATH,
    ResearchTaskStore,
    _call_adapted,
    _compact_anchor,
    _dispatch_step_tool,
    _hydrate_review,
    _strip_review_for_checkpoint,
    analyze_document_profile,
)
from prototype.tool_registry import (
    ToolCapability,
    ToolCapabilityRegistry,
    get_default_registry,
)
from prototype.v7_planner_tools import (
    audit_claim_strength_and_evidence_gaps,
    audit_cross_version_evidence_invalidation,
    audit_rebuttal_revision_consistency,
    has_unbacked_causal_claim_signal,
    run_cross_paper_verification,
    run_multimodal_figure_audit,
)

SCHEMA = 'lunheng.agent-orchestrator.v6'

VALID_RUN_STATUSES = (
    'planned',
    'running',
    'awaiting_human',
    'paused',
    'failed',
    'completed',
    'cancelled',
)
VALID_STEP_STATUSES = (
    'pending',
    'running',
    'completed',
    'awaiting_human',
    'paused',
    'skipped_precondition',
    'skipped_dependency',
    'failed',
    'cancelled',
    'rejected',
)
SENSITIVE_ACTIONS = (
    'close_finding_proposal',
    'approve_evolution',
    'confirm_evidence_sufficiency',
    'finalize_author_report',
    'external_side_effect',
)
ALLOWED_CHECKPOINT_DECISIONS = ('approve', 'reject', 'request_revision')

RUN_ID_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_-]{3,63}$')

ORCHESTRATOR_EPISTEMIC_NOTICE = (
    'V6 编排器严格区分运行前预估值与运行后实测消耗；离线确定性模式下模型调用为 0 且 '
    'tokens_reported=null（绝不伪造 Token 或虚拟进度）；绝不自动关闭规则工单，'
    '所有敏感操作强制暂停于作者人工确认关口（HITL）。'
)

# Target venue profiles mapped strictly to real submission_readiness dimension IDs.
_VENUE_PROFILES: dict[str, dict[str, Any]] = {
    'acl_emnlp': {
        'id': 'acl_emnlp',
        'label': 'ACL / EMNLP / NAACL（ARR 规范）',
        'pattern': re.compile(r'\b(?:acl|emnlp|naacl|coling|arr|eacl)\b', re.I),
        'required_dims': [
            'objective_conclusion',
            'numeric_consistency',
            'stat_recompute',
            'reproducibility_details',
            'data_code_availability',
            'limitations_boundary',
            'ethics_statement',
            'open_high_findings',
        ],
    },
    'neurips_icml': {
        'id': 'neurips_icml',
        'label': 'NeurIPS / ICML / ICLR（可复现性清单）',
        'pattern': re.compile(r'\b(?:neurips|nips|icml|iclr)\b', re.I),
        'required_dims': [
            'objective_conclusion',
            'table_figure_crossref',
            'numeric_consistency',
            'stat_recompute',
            'reproducibility_details',
            'data_code_availability',
            'limitations_boundary',
            'ethics_statement',
            'open_high_findings',
        ],
    },
    'nature_science': {
        'id': 'nature_science',
        'label': 'Nature / Science / Cell（Reporting Summary）',
        'pattern': re.compile(r'\b(?:nature|science|cell|lancet|pnas)\b', re.I),
        'required_dims': [
            'objective_conclusion',
            'citation_integrity',
            'numeric_consistency',
            'stat_recompute',
            'data_code_availability',
            'ethics_statement',
            'coi_funding',
            'author_contributions',
            'open_high_findings',
        ],
    },
    'ieee_cvpr': {
        'id': 'ieee_cvpr',
        'label': 'IEEE / CVPR / ICCV / ECCV',
        'pattern': re.compile(r'\b(?:ieee|cvpr|iccv|eccv|tpami|aaai|ijcai)\b', re.I),
        'required_dims': [
            'objective_conclusion',
            'table_figure_crossref',
            'numeric_consistency',
            'reproducibility_details',
            'data_code_availability',
            'limitations_boundary',
            'open_high_findings',
        ],
    },
    'generic_top_venue': {
        'id': 'generic_top_venue',
        'label': '通用顶会/期刊投稿规范基准',
        'pattern': re.compile(r'$^'),
        'required_dims': [
            'objective_conclusion',
            'table_figure_crossref',
            'citation_integrity',
            'numeric_consistency',
            'reproducibility_details',
            'data_code_availability',
            'limitations_boundary',
            'ethics_statement',
            'open_high_findings',
        ],
    },
}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


def _safe_loads(raw: str | None, default: Any) -> Any:
    if not raw:
        return copy.deepcopy(default)
    try:
        return json.loads(raw)
    except ValueError:
        return copy.deepcopy(default)


def valid_run_id(run_id: Any) -> bool:
    return isinstance(run_id, str) and bool(RUN_ID_RE.fullmatch(run_id))


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def _build_estimated_range_label(step_count: int, allow_model: bool, max_model_calls: int) -> str:
    low_calls = max(1, step_count)
    high_calls = low_calls + 2
    if allow_model and max_model_calls > 0:
        return (
            f'预估值：预计 {low_calls}–{high_calls} 次工具调用，含至多 {max_model_calls} 次模型调用'
            '（耗时与 Token 以实际返回为准）'
        )
    return (
        f'预估值：预计 {low_calls}–{high_calls} 次本地确定性工具调用，约 0.1–3.0 秒'
        '（0 模型调用，以实测为准）'
    )


def _normalize_budget(
    budget: dict[str, Any] | None,
    *,
    allow_model: bool,
    step_count: int,
) -> dict[str, Any]:
    raw = budget if isinstance(budget, dict) else {}

    def _pos_float(key: str, default: float, *, minimum: float = 0.01, maximum: float = 3600.0) -> float:
        val = raw.get(key, default)
        if val is None or val == '':
            return default
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            raise ValueError(f'budget.{key} 必须为正数。')
        fval = float(val)
        if fval < minimum or fval > maximum:
            raise ValueError(f'budget.{key} 超出允许范围 [{minimum}, {maximum}]。')
        return fval

    def _int_bound(key: str, default: int, *, minimum: int = 0, maximum: int = 500) -> int:
        val = raw.get(key, default)
        if val is None or val == '':
            return default
        if isinstance(val, bool) or not isinstance(val, int):
            raise ValueError(f'budget.{key} 必须为整数。')
        if val < minimum or val > maximum:
            raise ValueError(f'budget.{key} 超出允许范围 [{minimum}, {maximum}]。')
        return int(val)

    max_wall_s = _pos_float('max_wall_s', 30.0, minimum=0.0001)
    max_tool_calls = _int_bound('max_tool_calls', 12, minimum=1, maximum=200)
    default_model_cap = 4 if allow_model else 0
    max_model_calls = _int_bound('max_model_calls', default_model_cap, minimum=0, maximum=50)
    max_retries = _int_bound('max_retries', 2, minimum=0, maximum=10)
    max_concurrency = _int_bound('max_concurrency', 1, minimum=1, maximum=8)

    est_label = raw.get('estimated_range_label')
    if not isinstance(est_label, str) or '预估值' not in est_label:
        est_label = _build_estimated_range_label(step_count, allow_model, max_model_calls)

    return {
        'max_wall_s': max_wall_s,
        'max_tool_calls': max_tool_calls,
        'max_model_calls': max_model_calls,
        'max_retries': max_retries,
        'max_concurrency': max_concurrency,
        'estimated_range_label': est_label,
    }


def _recompute_usage(usage: dict[str, Any], steps: list[dict[str, Any]]) -> dict[str, Any]:
    out = dict(usage)
    out['elapsed_ms'] = max(0, int(out.get('elapsed_ms') or 0))
    out['tool_calls'] = max(0, int(out.get('tool_calls') or 0))
    out['model_calls'] = max(0, int(out.get('model_calls') or 0))
    out['retries'] = max(0, int(out.get('retries') or 0))
    out['steps_total'] = len(steps)
    out['steps_completed'] = sum(1 for s in steps if s.get('status') == 'completed')
    out['steps_skipped'] = sum(
        1 for s in steps if s.get('status') in ('skipped_precondition', 'skipped_dependency')
    )
    out['steps_failed'] = sum(1 for s in steps if s.get('status') == 'failed')
    out['skipped_already_completed_count'] = max(
        0, int(out.get('skipped_already_completed_count') or 0)
    )
    # Epistemic invariant: NEVER fabricate token counts when 0 model calls occurred.
    if out['model_calls'] == 0:
        out['tokens_reported'] = None
    elif 'tokens_reported' not in out:
        out['tokens_reported'] = None
    return out


# =============================================================================
# Persistent SQLite WAL Store (`v6_agent_runs`)
# =============================================================================
class V6AgentRunStore:
    """SQLite WAL store for V6 agent orchestration runs, sharing agent_tasks.sqlite3."""

    def __init__(self, db_path: Path | str | None = None):
        self.path = Path(db_path or DEFAULT_TASK_DB_PATH).resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # Ensure V5 `agent_tasks` WAL schema also coexists cleanly in the shared DB.
        ResearchTaskStore(self.path)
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
                """CREATE TABLE IF NOT EXISTS v6_agent_runs (
                    run_id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL DEFAULT '',
                    goal TEXT NOT NULL,
                    manuscript_title TEXT NOT NULL DEFAULT '未命名稿件',
                    status TEXT NOT NULL,
                    pause_reason TEXT,
                    idempotency_key TEXT,
                    allow_model INTEGER NOT NULL DEFAULT 0,
                    budget_json TEXT NOT NULL,
                    usage_json TEXT NOT NULL,
                    steps_json TEXT NOT NULL,
                    replan_history_json TEXT NOT NULL,
                    checkpoints_json TEXT NOT NULL,
                    trace_json TEXT NOT NULL,
                    context_json TEXT NOT NULL DEFAULT '{}',
                    error TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )"""
            )
            conn.execute(
                'CREATE INDEX IF NOT EXISTS idx_v6_runs_updated ON v6_agent_runs(updated_at DESC)'
            )
            conn.execute(
                'CREATE INDEX IF NOT EXISTS idx_v6_runs_project ON v6_agent_runs(project_id, updated_at DESC)'
            )
            conn.execute(
                'CREATE INDEX IF NOT EXISTS idx_v6_runs_idempotency ON v6_agent_runs(idempotency_key, project_id)'
            )

    @classmethod
    def _row_to_run(
        cls,
        row: sqlite3.Row,
        *,
        include_internal: bool = False,
        idempotent_replay: bool = False,
    ) -> dict[str, Any]:
        raw = dict(row)
        steps = _safe_loads(raw.get('steps_json'), [])
        if not isinstance(steps, list):
            steps = []
        budget = _safe_loads(raw.get('budget_json'), {})
        usage = _recompute_usage(_safe_loads(raw.get('usage_json'), {}), steps)
        replan_history = _safe_loads(raw.get('replan_history_json'), [])
        checkpoints = _safe_loads(raw.get('checkpoints_json'), [])
        trace = _safe_loads(raw.get('trace_json'), [])
        pending_cp = next(
            (cp for cp in checkpoints if isinstance(cp, dict) and cp.get('status') == 'pending'),
            None,
        )
        dag_validation = get_default_registry().validate_dag(steps)
        payload: dict[str, Any] = {
            'schema': SCHEMA,
            'run_id': raw['run_id'],
            'project_id': str(raw.get('project_id') or ''),
            'goal': raw['goal'],
            'manuscript_title': str(raw.get('manuscript_title') or '未命名稿件'),
            'status': raw['status'],
            'pause_reason': raw.get('pause_reason'),
            'idempotency_key': raw.get('idempotency_key'),
            'idempotent_replay': bool(idempotent_replay),
            'allow_model': bool(raw.get('allow_model')),
            'budget': budget,
            'usage': usage,
            'steps': steps,
            'dag_validation': dag_validation,
            'replan_history': replan_history,
            'checkpoints': checkpoints,
            'pending_checkpoint': pending_cp,
            'trace': trace,
            'error': raw.get('error'),
            'epistemic_notice': ORCHESTRATOR_EPISTEMIC_NOTICE,
            'created_at': raw['created_at'],
            'updated_at': raw['updated_at'],
        }
        if include_internal:
            payload['_context'] = _safe_loads(raw.get('context_json'), {})
        return payload

    def find_by_idempotency_key(
        self,
        idempotency_key: str,
        *,
        project_id: str = '',
    ) -> dict[str, Any] | None:
        key = str(idempotency_key or '').strip()
        if not key:
            return None
        with self._connect() as conn:
            row = conn.execute(
                """SELECT * FROM v6_agent_runs
                   WHERE idempotency_key = ? AND project_id = ? AND status != 'cancelled'
                   ORDER BY created_at DESC LIMIT 1""",
                (key, str(project_id or '')),
            ).fetchone()
        if row is None:
            return None
        return self._row_to_run(row, include_internal=False, idempotent_replay=True)

    def create_run(
        self,
        *,
        project_id: str,
        goal: str,
        manuscript_title: str,
        status: str,
        idempotency_key: str | None,
        allow_model: bool,
        budget: dict[str, Any],
        usage: dict[str, Any],
        steps: list[dict[str, Any]],
        replan_history: list[dict[str, Any]],
        checkpoints: list[dict[str, Any]],
        trace: list[dict[str, Any]],
        context: dict[str, Any],
        run_id: str | None = None,
        pause_reason: str | None = None,
    ) -> dict[str, Any]:
        if status not in VALID_RUN_STATUSES:
            raise ValueError(f'无效运行状态：{status}')
        rid = run_id or f'v6run_{uuid4().hex[:12]}'
        if not valid_run_id(rid):
            raise ValueError(f'无效 run_id：{rid}')
        now = _utc_now()
        with self._connect() as conn:
            conn.execute(
                """INSERT INTO v6_agent_runs (
                    run_id, project_id, goal, manuscript_title, status, pause_reason,
                    idempotency_key, allow_model, budget_json, usage_json, steps_json,
                    replan_history_json, checkpoints_json, trace_json, context_json,
                    error, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    rid,
                    str(project_id or ''),
                    str(goal),
                    str(manuscript_title or '未命名稿件'),
                    status,
                    pause_reason,
                    idempotency_key,
                    1 if allow_model else 0,
                    _canonical_json(budget),
                    _canonical_json(_recompute_usage(usage, steps)),
                    _canonical_json(steps),
                    _canonical_json(replan_history),
                    _canonical_json(checkpoints),
                    _canonical_json(trace),
                    _canonical_json(context),
                    None,
                    now,
                    now,
                ),
            )
            row = conn.execute('SELECT * FROM v6_agent_runs WHERE run_id = ?', (rid,)).fetchone()
        return self._row_to_run(row, include_internal=False)

    def get_run(self, run_id: str, *, include_internal: bool = False) -> dict[str, Any] | None:
        if not valid_run_id(run_id):
            raise ValueError('run_id 格式不正确。')
        with self._connect() as conn:
            row = conn.execute('SELECT * FROM v6_agent_runs WHERE run_id = ?', (run_id,)).fetchone()
        if row is None:
            return None
        return self._row_to_run(row, include_internal=include_internal)

    def list_runs(
        self,
        *,
        project_id: str | None = None,
        status: str | None = None,
        limit: int = 40,
    ) -> list[dict[str, Any]]:
        safe_limit = max(1, min(int(limit or 40), 200))
        if status is not None and status != '' and status not in VALID_RUN_STATUSES:
            raise ValueError(f'无效状态筛选：{status}')

        clauses: list[str] = []
        params: list[Any] = []
        if project_id is not None:
            clauses.append('project_id = ?')
            params.append(str(project_id))
        if status:
            clauses.append('status = ?')
            params.append(status)

        where = f'WHERE {" AND ".join(clauses)}' if clauses else ''
        params.append(safe_limit)
        with self._connect() as conn:
            rows = conn.execute(
                f'SELECT * FROM v6_agent_runs {where} ORDER BY updated_at DESC, rowid DESC LIMIT ?',
                tuple(params),
            ).fetchall()
        return [self._row_to_run(row, include_internal=False) for row in rows]

    def update_run(
        self,
        run_id: str,
        *,
        goal: str | None = None,
        status: str | None = None,
        pause_reason: Any = ...,
        allow_model: bool | None = None,
        budget: dict[str, Any] | None = None,
        usage: dict[str, Any] | None = None,
        steps: list[dict[str, Any]] | None = None,
        replan_history: list[dict[str, Any]] | None = None,
        checkpoints: list[dict[str, Any]] | None = None,
        trace: list[dict[str, Any]] | None = None,
        context: dict[str, Any] | None = None,
        error: Any = ...,
    ) -> dict[str, Any]:
        if not valid_run_id(run_id):
            raise ValueError('run_id 格式不正确。')
        if status is not None and status not in VALID_RUN_STATUSES:
            raise ValueError(f'无效运行状态：{status}')

        fields: list[str] = ['updated_at = ?']
        params: list[Any] = [_utc_now()]
        if goal is not None:
            fields.append('goal = ?')
            params.append(str(goal))
        if status is not None:
            fields.append('status = ?')
            params.append(status)
        if pause_reason is not ...:
            fields.append('pause_reason = ?')
            params.append(None if pause_reason is None else str(pause_reason))
        if allow_model is not None:
            fields.append('allow_model = ?')
            params.append(1 if allow_model else 0)
        if budget is not None:
            fields.append('budget_json = ?')
            params.append(_canonical_json(budget))
        if usage is not None:
            fields.append('usage_json = ?')
            params.append(_canonical_json(_recompute_usage(usage, steps) if steps is not None else usage))
        if steps is not None:
            fields.append('steps_json = ?')
            params.append(_canonical_json(steps))
        if replan_history is not None:
            fields.append('replan_history_json = ?')
            params.append(_canonical_json(replan_history))
        if checkpoints is not None:
            fields.append('checkpoints_json = ?')
            params.append(_canonical_json(checkpoints))
        if trace is not None:
            fields.append('trace_json = ?')
            params.append(_canonical_json(trace))
        if context is not None:
            fields.append('context_json = ?')
            params.append(_canonical_json(context))
        if error is not ...:
            fields.append('error = ?')
            params.append(None if error is None else str(error))

        params.append(run_id)
        with self._connect() as conn:
            cur = conn.execute(
                f'UPDATE v6_agent_runs SET {", ".join(fields)} WHERE run_id = ?',
                tuple(params),
            )
            if cur.rowcount == 0:
                raise ValueError(f'运行记录不存在：{run_id}')
            row = conn.execute('SELECT * FROM v6_agent_runs WHERE run_id = ?', (run_id,)).fetchone()
        return self._row_to_run(row, include_internal=False)


# =============================================================================
# Real V6 Tool Runners (Reusing V5 + Real Local Deterministic V6 Capabilities)
# =============================================================================
def _try_optional_v6_module(
    module_name: str,
    func_names: tuple[str, ...],
    **candidates: Any,
) -> dict[str, Any] | None:
    """Invoke a dedicated V6 module lazily when present, returning None if absent."""
    try:
        mod = importlib.import_module(module_name)
    except (ImportError, ModuleNotFoundError):
        return None
    for fn_name in func_names:
        fn = getattr(mod, fn_name, None)
        if callable(fn):
            res = _call_adapted(fn, **candidates)
            if isinstance(res, dict):
                return res
    return None


def _exec_evidence_intelligence(document: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    rev = ctx.get('review')
    if not isinstance(rev, dict):
        rev = run_deterministic_review(document)
        ctx['review'] = rev

    # Check if dedicated V6 evidence_intelligence module exists in workspace.
    ext = _try_optional_v6_module(
        'prototype.evidence_intelligence',
        ('analyze_evidence_intelligence', 'build_evidence_intelligence', 'evaluate_evidence_intelligence'),
        document=document,
        review=rev,
        computed_facts=ctx.get('computed_facts'),
    )

    from prototype.evidence_chain import build_evidence_chain
    from prototype.insights import build_insights

    chain = build_evidence_chain({'review': rev, 'input': document, 'history': []})
    insights = build_insights(document, rev)
    findings = [f for f in (rev.get('findings') or []) if isinstance(f, dict)]

    packets: list[dict[str, Any]] = []
    anchors: list[dict[str, Any]] = []
    confirmed_count = 0
    high_confirmed_count = 0
    unverified_count = 0

    for f in findings:
        fid = str(f.get('id') or '')
        status = str(f.get('status') or '')
        severity = str(f.get('severity') or 'medium')
        f_anchors = [a for a in (f.get('anchors') or []) if isinstance(a, dict)]
        source_files = sorted({
            str(a.get('source_path')).strip()
            for a in f_anchors
            if isinstance(a.get('source_path'), str) and a.get('source_path').strip()
        })

        if status == 'confirmed':
            confirmed_count += 1
            if severity == 'high':
                high_confirmed_count += 1
            sufficiency = 'multi_anchor_confirmed' if len(f_anchors) >= 2 else 'single_anchor_confirmed'
            action_hint = '需作者核对冲突原文/表格并提交修订材料，绝不自动关闭工单。'
        elif status in ('unverified', 'needs_verification'):
            unverified_count += 1
            sufficiency = 'evidence_gap_open'
            action_hint = '当前缺少直接计算/外部佐证材料，建议补充实验记录或原文献核验。'
        else:
            sufficiency = 'resolved_with_provenance'
            action_hint = '保留只读复核依据。'

        packets.append({
            'finding_id': fid,
            'title': str(f.get('title') or fid),
            'role': str(f.get('role') or ''),
            'status': status,
            'severity': severity,
            'anchor_count': len(f_anchors),
            'source_files': source_files,
            'sufficiency_status': sufficiency,
            'recommended_author_action': action_hint,
        })
        for a in f_anchors[:2]:
            if len(anchors) < 12:
                anchors.append(_compact_anchor(a, finding_id=fid))

    unbound_count = int((chain.get('counts') or {}).get('unbound') or 0)
    metrics = insights.get('metrics') if isinstance(insights.get('metrics'), dict) else {}
    needs_human_confirmation = bool(confirmed_count >= 1 or unbound_count > 0)

    intel_payload = {
        'source_module': 'prototype.evidence_intelligence' if ext is not None else 'prototype.evidence_chain + prototype.insights',
        'confirmed_count': confirmed_count,
        'high_severity_confirmed_count': high_confirmed_count,
        'unverified_count': unverified_count,
        'unbound_anchor_count': unbound_count,
        'chain_node_count': len(chain.get('nodes') or []),
        'chain_edge_count': len(chain.get('edges') or []),
        'anchored_coverage': metrics.get('anchored_coverage'),
        'source_linked_coverage': metrics.get('source_linked_coverage'),
        'needs_human_confirmation': needs_human_confirmation,
        'packets': packets[:15],
        'external_payload_present': ext is not None,
    }
    if ext is not None:
        intel_payload['external_summary'] = ext.get('summary')

    ctx['evidence_intelligence'] = intel_payload
    summary = (
        f"证据链智能研判完成：共分析 {len(packets)} 条工单（已确认 {confirmed_count} · "
        f"高严重度已确认 {high_confirmed_count} · 待核实 {unverified_count}），"
        f"证据链节点 {intel_payload['chain_node_count']} / 边 {intel_payload['chain_edge_count']}，"
        f"未绑定锚点 {unbound_count}；{'建议经作者人工确认关口核验后继续' if needs_human_confirmation else '未检出高风险已确认冲突'}。"
    )
    return {
        'findings_count': confirmed_count + unverified_count,
        'anchors': anchors,
        'summary': summary,
        'details': intel_payload,
    }


def _exec_evidence_invalidation(document: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    rev = ctx.get('review')
    if not isinstance(rev, dict):
        rev = run_deterministic_review(document)
        ctx['review'] = rev

    ext = _try_optional_v6_module(
        'prototype.evidence_invalidation',
        ('analyze_evidence_invalidation', 'check_evidence_invalidation', 'compute_invalidation'),
        document=document,
        review=rev,
        baseline_document=ctx.get('baseline_document'),
    )

    from prototype.computed_facts import compute_facts

    facts_bundle = ctx.get('computed_facts')
    if not isinstance(facts_bundle, dict):
        facts_bundle = compute_facts(document)
        ctx['computed_facts'] = facts_bundle

    manuscript = document.get('manuscript') if isinstance(document.get('manuscript'), dict) else {}
    paragraphs = [p for p in (manuscript.get('paragraphs') or []) if isinstance(p, dict) and p.get('id')]
    para_by_id = {str(p['id']): p for p in paragraphs}
    findings = [f for f in (rev.get('findings') or []) if isinstance(f, dict)]

    anchored_para_hashes: dict[str, str] = {}
    dependency_records: list[dict[str, Any]] = []
    anchors: list[dict[str, Any]] = []

    for f in findings:
        fid = str(f.get('id') or '')
        linked_pids: list[str] = []
        linked_quotes: list[dict[str, str]] = []
        for a in f.get('anchors') or []:
            if not isinstance(a, dict):
                continue
            pid = a.get('paragraph_id') or (a.get('ref') if str(a.get('ref') or '') in para_by_id else None)
            if isinstance(pid, str) and pid in para_by_id:
                text = str(para_by_id[pid].get('text') or '')
                anchored_para_hashes[pid] = _sha256_text(text)
                if pid not in linked_pids:
                    linked_pids.append(pid)
                q = str(a.get('quote') or a.get('context_quote') or '').strip()
                if q:
                    linked_quotes.append({'paragraph_id': pid, 'quote': q[:240]})
        dependency_records.append({
            'finding_id': fid,
            'status': f.get('status'),
            'paragraph_ids': linked_pids,
            'quotes': linked_quotes[:4],
        })

    current_fingerprints = {
        'input_hash': rev.get('input_hash') or digest(document),
        'manuscript_hash': digest(manuscript),
        'experiment_hash': digest(document.get('experiment') or {}),
        'references_hash': digest(document.get('references') or []),
        'facts_hash': facts_bundle.get('facts_hash'),
        'paragraph_hashes': anchored_para_hashes,
    }

    baseline_doc = (
        ctx.get('previous_document')
        if isinstance(ctx.get('previous_document'), dict)
        else (ctx.get('baseline_document') if isinstance(ctx.get('baseline_document'), dict) else None)
    )
    prev_fp = ctx.get('invalidation_fingerprints') if isinstance(ctx.get('invalidation_fingerprints'), dict) else None

    stale_items: list[dict[str, Any]] = []
    mode = 'baseline_established'
    cross_ver_report: dict[str, Any] | None = None

    if baseline_doc is not None:
        mode = 'delta_invalidation_check'
        cross_ver_report = audit_cross_version_evidence_invalidation(
            document,
            previous_doc=baseline_doc,
            prior_anchors=ctx.get('prior_anchors') if isinstance(ctx.get('prior_anchors'), list) else None,
            current_review=rev,
            rebuttal_text=ctx.get('rebuttal_text') if isinstance(ctx.get('rebuttal_text'), str) else None,
        )
        base_paras = {
            str(p['id']): str(p.get('text') or '')
            for p in ((baseline_doc.get('manuscript') or {}).get('paragraphs') or [])
            if isinstance(p, dict) and p.get('id')
        }
        for dep in dependency_records:
            changed_pids = []
            for pid in dep['paragraph_ids']:
                cur_text = str(para_by_id[pid].get('text') or '')
                old_text = base_paras.get(pid)
                if old_text is None:
                    changed_pids.append({'paragraph_id': pid, 'reason': 'added_or_relocated'})
                elif _sha256_text(old_text) != _sha256_text(cur_text):
                    changed_pids.append({'paragraph_id': pid, 'reason': 'context_changed'})
            if changed_pids:
                stale_items.append({
                    'finding_id': dep['finding_id'],
                    'invalidation_status': 'requires_recheck',
                    'changed_paragraphs': changed_pids,
                })
                if len(anchors) < 12:
                    anchors.append({
                        'kind': 'invalidation',
                        'ref': dep['finding_id'],
                        'finding_id': dep['finding_id'],
                        'paragraph_id': changed_pids[0]['paragraph_id'],
                        'label': f"{dep['finding_id']} · 依赖段落变动 ({changed_pids[0]['reason']})",
                        'quote': str(para_by_id[changed_pids[0]['paragraph_id']].get('text') or '')[:140],
                    })
        for c_anc in (cross_ver_report.get('anchors') or []):
            if len(anchors) < 12:
                anchors.append(c_anc)
    elif prev_fp is not None:
        mode = 'delta_invalidation_check'
        old_hashes = prev_fp.get('paragraph_hashes') if isinstance(prev_fp.get('paragraph_hashes'), dict) else {}
        for dep in dependency_records:
            changed_pids = [
                {'paragraph_id': pid, 'reason': 'hash_changed'}
                for pid in dep['paragraph_ids']
                if pid in old_hashes and old_hashes[pid] != anchored_para_hashes.get(pid)
            ]
            if changed_pids:
                stale_items.append({
                    'finding_id': dep['finding_id'],
                    'invalidation_status': 'requires_recheck',
                    'changed_paragraphs': changed_pids,
                })

    if not anchors:
        for pid in list(anchored_para_hashes)[:8]:
            anchors.append({
                'kind': 'paragraph',
                'ref': pid,
                'paragraph_id': pid,
                'label': f'§{pid} 证据依赖指纹 {anchored_para_hashes[pid][:10]}',
                'quote': str(para_by_id[pid].get('text') or '')[:140],
            })

    ctx['invalidation_fingerprints'] = current_fingerprints
    baseline_hash = digest(current_fingerprints)

    inv_anchors = (cross_ver_report or {}).get('invalidated_anchors') or []
    changed_fact_ids = (cross_ver_report or {}).get('changed_fact_ids') or []
    engine_invs = (cross_ver_report or {}).get('engine_invalidations') or []
    inv_locators = list((cross_ver_report or {}).get('locators') or [])
    for item in stale_items:
        for cp in item.get('changed_paragraphs') or []:
            pid = str(cp.get('paragraph_id') or '').strip()
            if pid and pid not in inv_locators:
                inv_locators.append(pid)
    inv_detected = bool(stale_items) or bool((cross_ver_report or {}).get('detected'))
    total_invalidated = max(len(stale_items), int((cross_ver_report or {}).get('findings_count') or 0))

    if mode == 'delta_invalidation_check':
        summary = (
            f"证据失效与跨版本依赖比对完成：识别 {len(stale_items)} 条需重检工单、"
            f"{len(inv_anchors)} 条失效旧版逐字锚点、{len(changed_fact_ids)} 项计算事实变更"
            f"与 {len(engine_invs)} 条 evidence_engine 跨版本失效项"
            f"（baseline={baseline_hash[:12]}）。"
        )
    else:
        summary = (
            f"已建立可验证证据失效依赖基线（baseline={baseline_hash[:12]}）："
            f"锁定 {len(dependency_records)} 条工单与 {len(anchored_para_hashes)} 个锚定段落 SHA-256 指纹，"
            '后续修订将精确追踪受影响证据。'
        )

    return {
        'findings_count': total_invalidated,
        'anchors': anchors,
        'summary': summary,
        'details': {
            'source_module': (
                'prototype.evidence_engine + prototype.revision'
                if cross_ver_report is not None
                else ('prototype.evidence_invalidation' if ext is not None else 'prototype.agent_orchestrator_v6 (sha256-dependency-tracker)')
            ),
            'mode': mode,
            'detected': inv_detected,
            'baseline_hash': baseline_hash,
            'tracked_finding_count': len(dependency_records),
            'tracked_paragraph_count': len(anchored_para_hashes),
            'stale_count': len(stale_items),
            'stale_items': stale_items[:15],
            'invalidated_anchors': inv_anchors[:20],
            'changed_fact_ids': changed_fact_ids[:20],
            'engine_invalidations': engine_invs[:20],
            'locators': inv_locators[:20],
            'fingerprints': {
                'input_hash': current_fingerprints['input_hash'],
                'facts_hash': current_fingerprints['facts_hash'],
                'manuscript_hash': current_fingerprints['manuscript_hash'],
            },
            'external_payload_present': ext is not None,
        },
    }


def _detect_venue_profile(goal: str, venue_target: str = '') -> dict[str, Any]:
    probe = f'{venue_target} {goal}'.strip()
    for key, profile in _VENUE_PROFILES.items():
        if key == 'generic_top_venue':
            continue
        if profile['pattern'].search(probe):
            return profile
    return _VENUE_PROFILES['generic_top_venue']


def _exec_venue_gap_analysis(
    document: dict[str, Any],
    ctx: dict[str, Any],
    *,
    goal: str = '',
) -> dict[str, Any]:
    rev = ctx.get('review')
    if not isinstance(rev, dict):
        rev = run_deterministic_review(document)
        ctx['review'] = rev

    venue_target = str(ctx.get('venue_target') or '')
    ext = _try_optional_v6_module(
        'prototype.venue_gap_analysis',
        ('analyze_venue_gaps', 'evaluate_venue_gaps', 'run_venue_gap_analysis'),
        document=document,
        review=rev,
        venue_target=venue_target or goal,
    )

    from prototype.submission_readiness import evaluate_submission_readiness

    readiness = evaluate_submission_readiness(document, rev)
    profile = _detect_venue_profile(goal, venue_target)
    dims = readiness.get('dimensions') if isinstance(readiness.get('dimensions'), list) else []
    dim_by_id = {str(d.get('id') or ''): d for d in dims if isinstance(d, dict)}

    gap_items: list[dict[str, Any]] = []
    anchors: list[dict[str, Any]] = []
    action_required_n = 0
    missing_decl_n = 0
    met_n = 0

    target_dim_ids = [did for did in profile['required_dims'] if did in dim_by_id]
    if not target_dim_ids:
        target_dim_ids = list(dim_by_id.keys())

    for did in target_dim_ids:
        dim = dim_by_id[did]
        st = str(dim.get('status') or '')
        if st in ('pass', 'not_applicable'):
            met_n += 1
            gap_status = 'met' if st == 'pass' else 'not_applicable'
        elif st == 'attention':
            action_required_n += 1
            gap_status = 'action_required'
        else:
            missing_decl_n += 1
            gap_status = 'missing_declaration'

        item = {
            'dimension_id': did,
            'title': dim.get('title') or did,
            'category': dim.get('category_label') or dim.get('category'),
            'gap_status': gap_status,
            'detail': dim.get('detail') or '',
            'action_hint': dim.get('action_hint') or '',
        }
        gap_items.append(item)
        if gap_status in ('action_required', 'missing_declaration') and len(anchors) < 12:
            ev = dim.get('evidence_anchors') if isinstance(dim.get('evidence_anchors'), list) else []
            first_ev = ev[0] if ev and isinstance(ev[0], dict) else {}
            anchors.append({
                'kind': str(first_ev.get('kind') or 'venue_gap'),
                'ref': str(first_ev.get('ref') or did),
                'paragraph_id': first_ev.get('paragraph_id'),
                'label': f"[{profile['id']}] {item['title']} · {gap_status}",
                'quote': str(first_ev.get('quote') or item['detail'])[:150],
            })

    total_gaps = action_required_n + missing_decl_n
    summary = (
        f"目标刊物规范差距体检完成（{profile['label']}）：核查 {len(gap_items)} 项关键规范，"
        f"已满足 {met_n} 项、须修订 {action_required_n} 项、未检出声明 {missing_decl_n} 项"
        '（仅作投稿前自查补齐，不预测录用结果）。'
    )
    return {
        'findings_count': total_gaps,
        'anchors': anchors,
        'summary': summary,
        'details': {
            'source_module': 'prototype.venue_gap_analysis' if ext is not None else 'prototype.submission_readiness (venue-profile-projection)',
            'venue_id': profile['id'],
            'venue_label': profile['label'],
            'checked_count': len(gap_items),
            'met_count': met_n,
            'action_required_count': action_required_n,
            'missing_declaration_count': missing_decl_n,
            'gaps': gap_items,
            'epistemic_notice': '目标刊物规范差距仅用于作者投稿前自查补齐，绝不代表编委意见，亦不预测录用概率。',
            'external_payload_present': ext is not None,
        },
    }


def _exec_claim_strength_audit(document: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    res = audit_claim_strength_and_evidence_gaps(document, review=ctx.get('review'))
    ctx['claim_strength_audit'] = res['details']
    return {
        'findings_count': res['findings_count'],
        'anchors': res['anchors'],
        'summary': res['summary'],
        'details': res['details'],
    }


def _exec_rebuttal_verification(document: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    prev_doc = (
        ctx.get('previous_document')
        if isinstance(ctx.get('previous_document'), dict)
        else (ctx.get('baseline_document') if isinstance(ctx.get('baseline_document'), dict) else None)
    )
    res = audit_rebuttal_revision_consistency(
        document,
        rebuttal_text=ctx.get('rebuttal_text') or '',
        reviewer_comments=ctx.get('reviewer_comments'),
        previous_document=prev_doc,
    )
    ctx['rebuttal_verification'] = res['details']
    return {
        'findings_count': res['findings_count'],
        'anchors': res['anchors'],
        'summary': res['summary'],
        'details': res['details'],
    }


def _exec_multimodal_figure_audit(document: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    res = run_multimodal_figure_audit(document, review=ctx.get('review'))
    return {
        'findings_count': res['findings_count'],
        'anchors': res['anchors'],
        'summary': res['summary'],
        'details': res['details'],
    }


def _exec_cross_paper_verification(document: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    res = run_cross_paper_verification(document, review=ctx.get('review'))
    return {
        'findings_count': res['findings_count'],
        'anchors': res['anchors'],
        'summary': res['summary'],
        'details': res['details'],
    }


def _dispatch_v6_tool(
    tool_name: str,
    document: dict[str, Any],
    ctx: dict[str, Any],
    *,
    goal: str,
    allow_model: bool,
    experience_store: Any = None,
) -> dict[str, Any]:
    if tool_name == 'evidence_intelligence':
        return _exec_evidence_intelligence(document, ctx)
    if tool_name == 'evidence_invalidation':
        return _exec_evidence_invalidation(document, ctx)
    if tool_name == 'venue_gap_analysis':
        return _exec_venue_gap_analysis(document, ctx, goal=goal)
    if tool_name == 'claim_strength_audit':
        return _exec_claim_strength_audit(document, ctx)
    if tool_name == 'rebuttal_verification':
        return _exec_rebuttal_verification(document, ctx)
    if tool_name == 'multimodal_figure_audit':
        return _exec_multimodal_figure_audit(document, ctx)
    if tool_name == 'cross_paper_verification':
        return _exec_cross_paper_verification(document, ctx)
    # Reuse all 8 real V5 tool runners directly with zero duplicate code.
    return _dispatch_step_tool(
        tool_name,
        document,
        ctx,
        goal=goal,
        allow_model=allow_model,
        experience_store=experience_store,
    )


# =============================================================================
# Precondition Evaluation, Step Builders & Fault Injection Helper
# =============================================================================
def _check_step_preconditions(
    cap: ToolCapability,
    profile: dict[str, Any],
    ctx: dict[str, Any],
    *,
    allow_model: bool,
) -> list[str]:
    missing: list[str] = []
    for cond in cap.preconditions:
        if cond == 'has_manuscript':
            if int(profile.get('paragraph_count') or 0) <= 0:
                missing.append(cond)
        elif cond == 'has_experiment':
            if not bool(profile.get('has_experiment')):
                missing.append(cond)
        elif cond == 'has_citations':
            if not bool(profile.get('has_references')):
                missing.append(cond)
        elif cond == 'has_review':
            if not isinstance(ctx.get('review'), dict):
                missing.append(cond)
        elif cond == 'has_baseline':
            if not isinstance(ctx.get('previous_document'), dict) and not isinstance(ctx.get('baseline_document'), dict):
                missing.append(cond)
        elif cond == 'has_rebuttal':
            reb = ctx.get('rebuttal_text')
            has_reb = (
                (isinstance(reb, str) and bool(reb.strip()))
                or (isinstance(reb, (list, dict)) and bool(reb))
                or bool(ctx.get('reviewer_comments'))
            )
            if not has_reb:
                missing.append(cond)
        elif cond == 'author_consent_if_model':
            # Offline fallback is always allowed when allow_model=False; when allow_model=True
            # explicit consent was passed by the caller.
            if allow_model not in (True, False):
                missing.append(cond)
    return missing


def _format_precondition_skip_reason(tool_name: str, missing: list[str], profile: dict[str, Any]) -> str:
    parts: list[str] = []
    for cond in missing:
        if cond == 'has_experiment':
            parts.append(
                f"缺少实验记录（test_rows={profile.get('test_row_count', 0)}, "
                f"train_ids={profile.get('train_id_count', 0)}）"
            )
        elif cond == 'has_citations':
            parts.append(f"缺少结构化参考文献条目（references={profile.get('reference_count', 0)}）")
        elif cond == 'has_review':
            parts.append('上游确定性规则审查尚未生成 review 对象')
        elif cond == 'has_manuscript':
            parts.append('稿件正文段落为空')
        elif cond == 'has_rebuttal':
            parts.append('未提供审稿回复信或审稿意见答复文本')
        elif cond == 'has_baseline':
            parts.append('未提供历史基线版本稿件')
        else:
            parts.append(f'缺少前置条件 {cond}')
    return f"前置条件未满足，已安全跳过 `{tool_name}`（0 重试、0 崩溃）：{'；'.join(parts)}。"


def _make_step_record(
    step_id: str,
    cap: ToolCapability,
    *,
    depends_on: list[str],
    reason: str,
    dynamically_added: bool = False,
    action_type: str | None = None,
) -> dict[str, Any]:
    step: dict[str, Any] = {
        'step_id': step_id,
        'tool_name': cap.name,
        'title': cap.title,
        'track': cap.track,
        'permission_level': cap.permission_level,
        'side_effects': cap.side_effects,
        'idempotent': cap.idempotent,
        'parallel_safe': cap.parallel_safe,
        'depends_on': list(dict.fromkeys(depends_on)),
        'reason': reason,
        'status': 'pending',
        'dynamically_added': bool(dynamically_added),
        'execution_count': 0,
        'attempts': 0,
        'elapsed_ms': 0,
        'findings_count': 0,
        'summary': '',
        'anchors': [],
        'details': {},
        'error': None,
        'skip_reason': None,
        'attempt_errors': [],
        'executed_at': None,
    }
    if cap.name == 'human_confirmation_gate' or action_type:
        step['action_type'] = (
            action_type if action_type in SENSITIVE_ACTIONS else 'confirm_evidence_sufficiency'
        )
    return step


def _should_inject_fault(
    inject_failure_step: Any,
    step_id: str,
    tool_name: str,
    attempt: int,
) -> str | None:
    if not inject_failure_step:
        return None
    if isinstance(inject_failure_step, str):
        if inject_failure_step in (step_id, tool_name):
            return f'Controlled fault injected at {step_id} ({tool_name}) on attempt {attempt}'
        return None
    if isinstance(inject_failure_step, dict):
        target = str(inject_failure_step.get('step') or inject_failure_step.get('tool') or '')
        if target not in (step_id, tool_name):
            return None
        fail_times = inject_failure_step.get('fail_times')
        if fail_times is None or attempt <= int(fail_times):
            return str(
                inject_failure_step.get('error')
                or f'Controlled fault injected at {step_id} ({tool_name}) on attempt {attempt}'
            )
    return None


def _merge_extra_context(
    *,
    venue_target: str = '',
    baseline_document: dict[str, Any] | None = None,
    previous_document: dict[str, Any] | None = None,
    prior_anchors: list[dict[str, Any]] | None = None,
    rebuttal_text: str | list[Any] | dict[str, Any] | None = None,
    reviewer_comments: list[Any] | str | None = None,
    rail_probe: dict[str, Any] | None = None,
    extra_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Normalize optional revision/rebuttal/rail context from kwargs and extra_context."""
    ec = extra_context if isinstance(extra_context, dict) else {}
    resolved_venue = str(venue_target or ec.get('venue_target') or '')
    prev_doc = (
        previous_document
        if isinstance(previous_document, dict)
        else (
            ec.get('previous_document')
            if isinstance(ec.get('previous_document'), dict)
            else (
                baseline_document
                if isinstance(baseline_document, dict)
                else (ec.get('baseline_document') if isinstance(ec.get('baseline_document'), dict) else None)
            )
        )
    )
    anchors = (
        prior_anchors
        if isinstance(prior_anchors, list)
        else (
            ec.get('prior_anchors')
            if isinstance(ec.get('prior_anchors'), list)
            else (ec.get('prior_evidence_anchors') if isinstance(ec.get('prior_evidence_anchors'), list) else None)
        )
    )
    reb = rebuttal_text if rebuttal_text is not None else (
        ec.get('rebuttal_text') if ec.get('rebuttal_text') is not None else ec.get('rebuttal')
    )
    rev_comments = reviewer_comments if reviewer_comments is not None else ec.get('reviewer_comments')
    probe = rail_probe if isinstance(rail_probe, dict) else (
        ec.get('rail_probe') if isinstance(ec.get('rail_probe'), dict) else None
    )

    out: dict[str, Any] = {'venue_target': resolved_venue}
    if prev_doc is not None:
        out['previous_document'] = copy.deepcopy(prev_doc)
        out['baseline_document'] = copy.deepcopy(prev_doc)
    if anchors is not None:
        out['prior_anchors'] = copy.deepcopy(anchors)
    if reb is not None and (not isinstance(reb, str) or reb.strip()):
        out['rebuttal_text'] = copy.deepcopy(reb)
    if rev_comments is not None:
        out['reviewer_comments'] = copy.deepcopy(rev_comments)
    if probe is not None:
        out['rail_probe'] = copy.deepcopy(probe)
    return out


def _build_initial_steps(
    registry: ToolCapabilityRegistry,
    goal: str,
    document: dict[str, Any],
    *,
    allow_model: bool,
    venue_target: str = '',
    baseline_document: dict[str, Any] | None = None,
    previous_document: dict[str, Any] | None = None,
    prior_anchors: list[dict[str, Any]] | None = None,
    rebuttal_text: str | list[Any] | dict[str, Any] | None = None,
    reviewer_comments: list[Any] | str | None = None,
    rail_probe: dict[str, Any] | None = None,
    extra_tools: list[str] | None = None,
) -> list[dict[str, Any]]:
    prev_doc = previous_document if isinstance(previous_document, dict) else baseline_document
    selected = registry.select_tools_for_goal(
        goal,
        {
            'document': document,
            'allow_model': allow_model,
            'venue_target': venue_target,
            'baseline_document': prev_doc,
            'previous_document': prev_doc,
            'prior_anchors': prior_anchors,
            'rebuttal_text': rebuttal_text,
            'reviewer_comments': reviewer_comments,
            'rail_probe': rail_probe,
        },
        extra_tools=extra_tools,
    )
    tool_to_sid = {item['tool_name']: f'step_{idx}' for idx, item in enumerate(selected, 1)}
    steps: list[dict[str, Any]] = []
    for item in selected:
        cap = registry.require(item['tool_name'])
        dep_sids = [tool_to_sid[t] for t in item['depends_on_tools'] if t in tool_to_sid]
        action_type = 'finalize_author_report' if cap.name == 'human_confirmation_gate' else None
        steps.append(
            _make_step_record(
                tool_to_sid[cap.name],
                cap,
                depends_on=dep_sids,
                reason=item['reason'],
                action_type=action_type,
            )
        )
    return steps


def _next_replan_step_id(steps: list[dict[str, Any]], suffix: str) -> str:
    existing = {str(s.get('step_id') or '') for s in steps}
    idx = len(steps) + 1
    while True:
        cand = f'step_{idx}_{suffix}'
        if cand not in existing:
            return cand
        idx += 1


def _build_checkpoint_evidence_summary(ctx: dict[str, Any], steps: list[dict[str, Any]]) -> str:
    rev = ctx.get('review') if isinstance(ctx.get('review'), dict) else {}
    findings = [f for f in (rev.get('findings') or []) if isinstance(f, dict)]
    confirmed = [f for f in findings if f.get('status') == 'confirmed']
    unverified = [f for f in findings if f.get('status') in ('unverified', 'needs_verification')]
    high_confirmed = [f for f in confirmed if f.get('severity') == 'high']
    done_tools = [s['tool_name'] for s in steps if s.get('status') == 'completed']
    confirmed_ids = ', '.join(str(f.get('id') or '') for f in confirmed[:5]) or '无'
    return (
        f"已完成工具：[{', '.join(done_tools) or '无'}]。"
        f"轨道 A 检出已确认工单 {len(confirmed)} 条（高严重度 {len(high_confirmed)} 条：{confirmed_ids}）、"
        f"待核实 {len(unverified)} 条。请作者核对逐字锚点证据后显式选择批准继续、退回或要求修订。"
    )


# =============================================================================
# Core Checkpointed Orchestrator Loop (Dynamic Replan + HITL + Budget + Retry)
# =============================================================================
def _run_orchestrator_loop(
    store: V6AgentRunStore,
    registry: ToolCapabilityRegistry,
    run_id: str,
    document: dict[str, Any],
    *,
    goal: str,
    allow_model: bool,
    budget: dict[str, Any],
    usage: dict[str, Any],
    steps: list[dict[str, Any]],
    replan_history: list[dict[str, Any]],
    checkpoints: list[dict[str, Any]],
    trace: list[dict[str, Any]],
    internal_ctx: dict[str, Any],
    pause_after_step: int | None = None,
    is_resume: bool = False,
    experience_store: Any = None,
    inject_failure_step: Any = None,
) -> dict[str, Any]:
    profile = analyze_document_profile(document)
    ctx: dict[str, Any] = {}
    hydrated_review = _hydrate_review(internal_ctx.get('review'), document)
    if hydrated_review is not None:
        ctx['review'] = hydrated_review
    for key in (
        'computed_facts',
        'evidence_intelligence',
        'invalidation_fingerprints',
        'venue_target',
        'claim_strength_audit',
        'rebuttal_verification',
        'prior_anchors',
        'rebuttal_text',
        'reviewer_comments',
        'rail_probe',
    ):
        if internal_ctx.get(key) is not None:
            ctx[key] = copy.deepcopy(internal_ctx[key])
    if isinstance(internal_ctx.get('previous_document'), dict):
        ctx['previous_document'] = copy.deepcopy(internal_ctx['previous_document'])
        ctx['baseline_document'] = copy.deepcopy(internal_ctx['previous_document'])
    elif isinstance(internal_ctx.get('baseline_document'), dict):
        ctx['baseline_document'] = copy.deepcopy(internal_ctx['baseline_document'])
        ctx['previous_document'] = copy.deepcopy(internal_ctx['baseline_document'])

    def _log(event: str, **payload: Any) -> None:
        trace.append({'timestamp': _utc_now(), 'event': event, **payload})

    def _compact_context() -> dict[str, Any]:
        out: dict[str, Any] = {
            'review': _strip_review_for_checkpoint(ctx['review']) if isinstance(ctx.get('review'), dict) else None,
            'computed_facts': ctx.get('computed_facts') if isinstance(ctx.get('computed_facts'), dict) else None,
            'evidence_intelligence': ctx.get('evidence_intelligence') if isinstance(ctx.get('evidence_intelligence'), dict) else None,
            'invalidation_fingerprints': ctx.get('invalidation_fingerprints') if isinstance(ctx.get('invalidation_fingerprints'), dict) else None,
            'claim_strength_audit': ctx.get('claim_strength_audit') if isinstance(ctx.get('claim_strength_audit'), dict) else None,
            'rebuttal_verification': ctx.get('rebuttal_verification') if isinstance(ctx.get('rebuttal_verification'), dict) else None,
            'venue_target': ctx.get('venue_target') or '',
        }
        prev_doc = ctx.get('previous_document') if isinstance(ctx.get('previous_document'), dict) else ctx.get('baseline_document')
        if isinstance(prev_doc, dict):
            out['previous_document'] = prev_doc
            out['baseline_document'] = prev_doc
        if isinstance(ctx.get('prior_anchors'), list):
            out['prior_anchors'] = ctx['prior_anchors']
        if ctx.get('rebuttal_text') is not None:
            out['rebuttal_text'] = ctx['rebuttal_text']
        if ctx.get('reviewer_comments') is not None:
            out['reviewer_comments'] = ctx['reviewer_comments']
        if isinstance(ctx.get('rail_probe'), dict):
            out['rail_probe'] = ctx['rail_probe']
        return out

    def _persist(status: str, *, pause_reason: str | None = None, err: str | None = None) -> dict[str, Any]:
        computed_usage = _recompute_usage(usage, steps)
        usage.update(computed_usage)
        return store.update_run(
            run_id,
            goal=goal,
            status=status,
            pause_reason=pause_reason,
            allow_model=allow_model,
            budget=budget,
            usage=usage,
            steps=steps,
            replan_history=replan_history,
            checkpoints=checkpoints,
            trace=trace,
            context=_compact_context(),
            error=err,
        )

    # On resume/replan: explicitly count and preserve already-completed idempotent steps
    # so zero already-completed idempotent work is ever recomputed.
    if is_resume:
        skipped_now = 0
        for step in steps:
            if step.get('status') == 'completed' and step.get('idempotent', True):
                skipped_now += 1
                _log(
                    'skip_already_completed',
                    step_id=step['step_id'],
                    tool_name=step['tool_name'],
                    execution_count=int(step.get('execution_count') or 1),
                )
            elif step.get('status') in ('paused', 'failed', 'skipped_dependency'):
                step['status'] = 'pending'
                step['error'] = None
        usage['skipped_already_completed_count'] = int(usage.get('skipped_already_completed_count') or 0) + skipped_now

    executed_this_call = 0
    final_status: str | None = None
    final_pause_reason: str | None = None
    first_error: str | None = None
    loop_t0 = time.perf_counter()

    while True:
        dag = registry.validate_dag(steps)
        if not dag['valid']:
            first_error = 'DAG 校验失败：' + '；'.join(dag['errors'])
            _log('dag_validation_failed', errors=dag['errors'])
            final_status = 'failed'
            break

        step_by_id = {s['step_id']: s for s in steps}
        # Pick the next runnable pending step in strict topological order (never starved by sibling gates).
        next_step: dict[str, Any] | None = None
        for sid in dag['topological_order']:
            cand = step_by_id[sid]
            if cand.get('status') != 'pending':
                continue
            cdeps = cand.get('depends_on') if isinstance(cand.get('depends_on'), list) else []
            if any(
                (step_by_id.get(d) or {}).get('status') in ('pending', 'running', 'awaiting_human', 'paused')
                for d in cdeps
            ):
                continue
            next_step = cand
            break

        if next_step is None:
            break

        sid = next_step['step_id']
        tool_name = next_step['tool_name']
        cap = registry.require(tool_name)

        # 1. Dependency gate check
        deps = next_step.get('depends_on') if isinstance(next_step.get('depends_on'), list) else []
        failed_deps = [
            d for d in deps
            if (step_by_id.get(d) or {}).get('status') in ('failed', 'cancelled', 'rejected', 'skipped_dependency')
        ]
        if failed_deps:
            next_step['status'] = 'skipped_dependency'
            next_step['skip_reason'] = f"前置依赖未成功完成：{', '.join(failed_deps)}"
            next_step['summary'] = next_step['skip_reason']
            _log('step_skipped_dependency', step_id=sid, tool_name=tool_name, failed_deps=failed_deps)
            _persist('running', err=first_error)
            continue

        blocking_deps = [
            d for d in deps
            if (step_by_id.get(d) or {}).get('status') not in ('completed', 'skipped_precondition')
        ]
        if blocking_deps:
            # An upstream step is awaiting_human or paused; halt cleanly.
            break

        # 2. Human-in-the-Loop Sensitive Action Gate
        is_human_gate = (
            cap.track == 'human_gate'
            or cap.permission_level == 'human_approval_required'
            or cap.side_effects == 'author_decision_required'
        )
        if is_human_gate:
            existing_cp = next(
                (cp for cp in reversed(checkpoints) if cp.get('step_id') == sid),
                None,
            )
            if existing_cp and existing_cp.get('status') == 'approved':
                next_step['status'] = 'completed'
                next_step['execution_count'] = int(next_step.get('execution_count') or 0) + 1
                next_step['executed_at'] = _utc_now()
                next_step['summary'] = (
                    f"作者已批准关口 `{existing_cp['checkpoint_id']}`"
                    + (f"（备注：{existing_cp.get('author_note')}）" if existing_cp.get('author_note') else '')
                    + '，工作流获准继续。'
                )
                next_step['details'] = {
                    'checkpoint_id': existing_cp['checkpoint_id'],
                    'action_type': existing_cp['action_type'],
                    'decision': 'approve',
                    'author_note': existing_cp.get('author_note') or '',
                }
                _log('checkpoint_step_completed', step_id=sid, checkpoint_id=existing_cp['checkpoint_id'])
                _persist('running', err=first_error)
                continue

            # Create pending HITL checkpoint and pause run cleanly at `awaiting_human`.
            action_type = str(next_step.get('action_type') or 'confirm_evidence_sufficiency')
            if action_type not in SENSITIVE_ACTIONS:
                action_type = 'confirm_evidence_sufficiency'
            cp_id = existing_cp['checkpoint_id'] if (existing_cp and existing_cp.get('status') == 'pending') else f'chk_{uuid4().hex[:10]}'
            if not existing_cp or existing_cp.get('status') != 'pending':
                cp = {
                    'checkpoint_id': cp_id,
                    'step_id': sid,
                    'tool_name': tool_name,
                    'action_type': action_type,
                    'reason': next_step.get('reason') or '检测到需作者人工确认的敏感审计动作。',
                    'evidence_summary': _build_checkpoint_evidence_summary(ctx, steps),
                    'allowed_decisions': list(ALLOWED_CHECKPOINT_DECISIONS),
                    'status': 'pending',
                    'decision': None,
                    'author_note': '',
                    'created_at': _utc_now(),
                    'resolved_at': None,
                }
                checkpoints.append(cp)
            next_step['status'] = 'awaiting_human'
            next_step['summary'] = f'已暂停于作者人工确认关口（{cp_id} · {action_type}），等待作者审批。'
            _log(
                'checkpoint_paused',
                step_id=sid,
                checkpoint_id=cp_id,
                action_type=action_type,
            )
            final_status = 'awaiting_human'
            final_pause_reason = 'human_checkpoint'
            break

        # 3. Precondition check BEFORE consuming budget or invoking tool
        missing_pre = _check_step_preconditions(cap, profile, ctx, allow_model=allow_model)
        if missing_pre:
            reason_msg = _format_precondition_skip_reason(tool_name, missing_pre, profile)
            next_step['status'] = 'skipped_precondition'
            next_step['skip_reason'] = reason_msg
            next_step['summary'] = reason_msg
            next_step['details'] = {
                'missing_preconditions': missing_pre,
                'profile_snapshot': {
                    'test_row_count': profile.get('test_row_count', 0),
                    'train_id_count': profile.get('train_id_count', 0),
                    'reference_count': profile.get('reference_count', 0),
                },
            }
            next_step['executed_at'] = _utc_now()
            _log(
                'step_skipped_precondition',
                step_id=sid,
                tool_name=tool_name,
                missing_preconditions=missing_pre,
                reason=reason_msg,
            )
            _persist('running', err=first_error)
            continue

        # 4. Budget enforcement BEFORE executing step
        wall_elapsed_s = max(
            float(usage.get('elapsed_ms') or 0) / 1000.0,
            time.perf_counter() - loop_t0,
        )
        budget_exceeded: tuple[str, Any, Any] | None = None
        if int(usage.get('tool_calls') or 0) >= int(budget['max_tool_calls']):
            budget_exceeded = ('max_tool_calls', usage['tool_calls'], budget['max_tool_calls'])
        elif wall_elapsed_s >= float(budget['max_wall_s']):
            budget_exceeded = ('max_wall_s', round(wall_elapsed_s, 4), budget['max_wall_s'])
        elif cap.track == 'B_agent' and allow_model and int(usage.get('model_calls') or 0) >= int(budget['max_model_calls']):
            budget_exceeded = ('max_model_calls', usage['model_calls'], budget['max_model_calls'])

        if budget_exceeded is not None:
            limit_name, used_val, limit_val = budget_exceeded
            for rem in steps:
                if rem.get('status') == 'pending':
                    rem['status'] = 'paused'
            _log(
                'budget_limit_reached',
                step_id=sid,
                tool_name=tool_name,
                limit_name=limit_name,
                used=used_val,
                limit=limit_val,
            )
            final_status = 'paused'
            final_pause_reason = 'budget_limit_reached'
            break

        # 5. Execute real tool with retry_policy & budget.max_retries enforcement
        next_step['status'] = 'running'
        retry_policy = cap.retry_policy
        tool_max_retries = int(retry_policy.get('max_retries') or 0)
        backoff_ms = int(retry_policy.get('backoff_ms') or 0)
        retryable_errors = set(retry_policy.get('retryable_errors') or [])

        attempt = 0
        step_succeeded = False
        last_exc_msg: str | None = None

        while True:
            attempt += 1
            if attempt > 1:
                usage['retries'] = int(usage.get('retries') or 0) + 1
                _log(
                    'step_retry',
                    step_id=sid,
                    tool_name=tool_name,
                    attempt=attempt,
                    backoff_ms_planned=backoff_ms,
                    retries_used=usage['retries'],
                )

            usage['tool_calls'] = int(usage.get('tool_calls') or 0) + 1
            t0 = time.perf_counter()
            try:
                injected_msg = _should_inject_fault(inject_failure_step, sid, tool_name, attempt)
                if injected_msg is not None:
                    raise RuntimeError(injected_msg)

                tool_out = _dispatch_v6_tool(
                    tool_name,
                    document,
                    ctx,
                    goal=goal,
                    allow_model=allow_model,
                    experience_store=experience_store,
                )
                elapsed = max(0, int(round((time.perf_counter() - t0) * 1000)))
                usage['elapsed_ms'] = int(usage.get('elapsed_ms') or 0) + elapsed

                details = tool_out.get('details') if isinstance(tool_out.get('details'), dict) else {}
                if tool_name == 'react_deep_investigation' and details.get('model') is not None:
                    usage['model_calls'] = int(usage.get('model_calls') or 0) + 1

                next_step['status'] = 'completed'
                next_step['execution_count'] = int(next_step.get('execution_count') or 0) + 1
                next_step['attempts'] = attempt
                next_step['elapsed_ms'] = int(next_step.get('elapsed_ms') or 0) + elapsed
                next_step['findings_count'] = int(tool_out.get('findings_count') or 0)
                next_step['anchors'] = tool_out.get('anchors') if isinstance(tool_out.get('anchors'), list) else []
                next_step['summary'] = str(tool_out.get('summary') or '')
                next_step['details'] = details
                next_step['error'] = None
                next_step['executed_at'] = _utc_now()
                _log(
                    'step_completed',
                    step_id=sid,
                    tool_name=tool_name,
                    attempt=attempt,
                    elapsed_ms=elapsed,
                    findings_count=next_step['findings_count'],
                )
                step_succeeded = True
                break
            except Exception as exc:
                elapsed = max(0, int(round((time.perf_counter() - t0) * 1000)))
                usage['elapsed_ms'] = int(usage.get('elapsed_ms') or 0) + elapsed
                err_name = type(exc).__name__
                last_exc_msg = f'{err_name}: {exc}'
                next_step.setdefault('attempt_errors', []).append({
                    'attempt': attempt,
                    'error': last_exc_msg,
                    'elapsed_ms': elapsed,
                    'timestamp': _utc_now(),
                })
                can_retry = (
                    err_name in retryable_errors
                    and (attempt - 1) < tool_max_retries
                    and int(usage.get('retries') or 0) < int(budget['max_retries'])
                    and int(usage.get('tool_calls') or 0) < int(budget['max_tool_calls'])
                )
                if can_retry:
                    continue

                next_step['status'] = 'failed'
                next_step['execution_count'] = int(next_step.get('execution_count') or 0) + 1
                next_step['attempts'] = attempt
                next_step['elapsed_ms'] = int(next_step.get('elapsed_ms') or 0) + elapsed
                next_step['error'] = last_exc_msg
                next_step['summary'] = f'步骤执行失败（共尝试 {attempt} 次）：{last_exc_msg}'
                next_step['executed_at'] = _utc_now()
                if first_error is None:
                    first_error = last_exc_msg
                _log(
                    'step_failed',
                    step_id=sid,
                    tool_name=tool_name,
                    attempts=attempt,
                    error=last_exc_msg,
                )
                break

        executed_this_call += 1

        # On hard failure after retries, halt cleanly so caller can inspect & recover via resume_v6_task.
        if not step_succeeded:
            for rem in steps:
                if rem.get('status') == 'pending':
                    if sid in (rem.get('depends_on') or []):
                        rem['status'] = 'skipped_dependency'
                        rem['skip_reason'] = f'前置步骤 {sid} 执行失败，已跳过。'
                        rem['summary'] = rem['skip_reason']
                    else:
                        rem['status'] = 'paused'
            final_status = 'failed'
            break

        # 6. Dynamic Mid-Run Replanning based on REAL step output!
        if tool_name == 'deterministic_audit':
            rev_details = next_step.get('details') if isinstance(next_step.get('details'), dict) else {}
            confirmed_count = int(rev_details.get('confirmed') or 0)
            rev_findings = (ctx.get('review') or {}).get('findings') or []
            high_confirmed = [
                f for f in rev_findings
                if isinstance(f, dict) and f.get('status') == 'confirmed' and f.get('severity') == 'high'
            ]
            if confirmed_count >= 1:
                existing_tools = {s['tool_name'] for s in steps}
                added_step_ids: list[str] = []
                added_tools: list[str] = []
                ev_sid: str | None = None

                if 'evidence_intelligence' not in existing_tools:
                    ev_cap = registry.require('evidence_intelligence')
                    ev_sid = _next_replan_step_id(steps, 'ev_intel')
                    ev_step = _make_step_record(
                        ev_sid,
                        ev_cap,
                        depends_on=[sid],
                        reason=(
                            f'动态重规划触发：{sid} 检出 {confirmed_count} 条已确认工单'
                            f'（高严重度 {len(high_confirmed)} 条），自动增补证据链充分性智能研判。'
                        ),
                        dynamically_added=True,
                    )
                    # Insert evidence_intelligence before any pending human_confirmation_gate.
                    gate_idx = next(
                        (i for i, s in enumerate(steps) if s['tool_name'] == 'human_confirmation_gate' and s['status'] == 'pending'),
                        None,
                    )
                    if gate_idx is not None:
                        steps.insert(gate_idx, ev_step)
                    else:
                        steps.append(ev_step)
                    added_step_ids.append(ev_sid)
                    added_tools.append('evidence_intelligence')
                else:
                    ev_sid = next(
                        (s['step_id'] for s in steps if s['tool_name'] == 'evidence_intelligence'),
                        sid,
                    )

                if 'human_confirmation_gate' not in existing_tools:
                    gate_cap = registry.require('human_confirmation_gate')
                    gate_sid = _next_replan_step_id(steps, 'human_gate')
                    gate_deps = [ev_sid] if ev_sid else [sid]
                    gate_step = _make_step_record(
                        gate_sid,
                        gate_cap,
                        depends_on=gate_deps,
                        reason=(
                            f'动态重规划触发：针对 {confirmed_count} 条已确认冲突（高严重度 {len(high_confirmed)} 条），'
                            '增补作者人工确认关口（confirm_evidence_sufficiency），绝不自动关闭工单。'
                        ),
                        dynamically_added=True,
                        action_type='confirm_evidence_sufficiency',
                    )
                    steps.append(gate_step)
                    added_step_ids.append(gate_sid)
                    added_tools.append('human_confirmation_gate')
                else:
                    # Ensure pre-existing pending gate waits for newly spliced evidence_intelligence.
                    for s in steps:
                        if s['tool_name'] == 'human_confirmation_gate' and s.get('status') == 'pending':
                            if ev_sid and ev_sid not in s['depends_on']:
                                s['depends_on'].append(ev_sid)
                            s['action_type'] = 'confirm_evidence_sufficiency'

                if added_step_ids:
                    replan_entry = {
                        'replan_id': f'replan_{len(replan_history) + 1}',
                        'trigger_step': sid,
                        'trigger_tool': tool_name,
                        'reason': (
                            f"轨道 A 确定性审查检出 {confirmed_count} 条已确认冲突"
                            f"（含 {len(high_confirmed)} 条高严重度工单），"
                            f"动态增补 {', '.join(added_tools)} 并维持作者人工确认边界。"
                        ),
                        'added_steps': added_step_ids,
                        'added_tools': added_tools,
                        'skipped_steps': [],
                        'confirmed_findings_count': confirmed_count,
                        'high_severity_confirmed_count': len(high_confirmed),
                        'timestamp': _utc_now(),
                    }
                    replan_history.append(replan_entry)
                    budget['estimated_range_label'] = _build_estimated_range_label(
                        len(steps), allow_model, int(budget['max_model_calls'])
                    )
                    _log('dynamic_replan', **replan_entry)

            # V7 General Dynamic Replanning (zero case-ID rules):
            # A. When deterministic_audit finds 0 confirmed issues on a manuscript containing
            #    unbacked quantitative causal / observational-overclaim prose, splice `claim_strength_audit`.
            existing_tools_now = {s['tool_name'] for s in steps}
            v7_added_ids: list[str] = []
            v7_added_tools: list[str] = []
            v7_reasons: list[str] = []

            if (
                confirmed_count == 0
                and 'claim_strength_audit' not in existing_tools_now
                and registry.get('claim_strength_audit') is not None
                and has_unbacked_causal_claim_signal(document)
            ):
                cs_cap = registry.require('claim_strength_audit')
                cs_sid = _next_replan_step_id(steps, 'claim_str')
                steps.append(
                    _make_step_record(
                        cs_sid,
                        cs_cap,
                        depends_on=[sid],
                        reason='动态重规划触发：确定性基线未检出已确认数值冲突，但正文存在无实验/表格支撑的定量因果宣称，自动增补主张强度审计。',
                        dynamically_added=True,
                    )
                )
                v7_added_ids.append(cs_sid)
                v7_added_tools.append('claim_strength_audit')
                v7_reasons.append('无实验支撑定量因果语言触发 claim_strength_audit')

            # B. When previous_document / baseline_document is supplied in run context and
            #    `evidence_invalidation` wasn't scheduled yet, dynamically splice it.
            has_prev_doc = isinstance(ctx.get('previous_document'), dict) or isinstance(ctx.get('baseline_document'), dict)
            if (
                has_prev_doc
                and 'evidence_invalidation' not in existing_tools_now
                and registry.get('evidence_invalidation') is not None
            ):
                inv_cap = registry.require('evidence_invalidation')
                inv_sid = _next_replan_step_id(steps, 'ev_inval')
                steps.append(
                    _make_step_record(
                        inv_sid,
                        inv_cap,
                        depends_on=[sid],
                        reason='动态重规划触发：上下文包含历史基线版本稿件，自动增补跨版本证据失效追踪。',
                        dynamically_added=True,
                    )
                )
                v7_added_ids.append(inv_sid)
                v7_added_tools.append('evidence_invalidation')
                v7_reasons.append('历史版本上下文触发 evidence_invalidation')

            # C. When rebuttal_text or reviewer_comments is supplied in run context and
            #    `rebuttal_verification` wasn't scheduled yet, dynamically splice it.
            reb_ctx = ctx.get('rebuttal_text')
            has_reb_ctx = (
                (isinstance(reb_ctx, str) and bool(reb_ctx.strip()))
                or (isinstance(reb_ctx, (list, dict)) and bool(reb_ctx))
                or bool(ctx.get('reviewer_comments'))
            )
            if (
                has_reb_ctx
                and 'rebuttal_verification' not in existing_tools_now
                and registry.get('rebuttal_verification') is not None
            ):
                rb_cap = registry.require('rebuttal_verification')
                rb_sid = _next_replan_step_id(steps, 'reb_verify')
                steps.append(
                    _make_step_record(
                        rb_sid,
                        rb_cap,
                        depends_on=[sid],
                        reason='动态重规划触发：上下文包含作者审稿回复信/审稿意见答复，自动增补回复信与修订稿数值一致性核验。',
                        dynamically_added=True,
                    )
                )
                v7_added_ids.append(rb_sid)
                v7_added_tools.append('rebuttal_verification')
                v7_reasons.append('审稿回复上下文触发 rebuttal_verification')

            if v7_added_ids:
                replan_entry = {
                    'replan_id': f'replan_{len(replan_history) + 1}',
                    'trigger_step': sid,
                    'trigger_tool': tool_name,
                    'reason': '；'.join(v7_reasons),
                    'added_steps': v7_added_ids,
                    'added_tools': v7_added_tools,
                    'skipped_steps': [],
                    'confirmed_findings_count': confirmed_count,
                    'high_severity_confirmed_count': len(high_confirmed),
                    'timestamp': _utc_now(),
                }
                replan_history.append(replan_entry)
                budget['estimated_range_label'] = _build_estimated_range_label(
                    len(steps), allow_model, int(budget['max_model_calls'])
                )
                _log('dynamic_replan', **replan_entry)

        elif tool_name == 'evidence_intelligence':
            ev_details = next_step.get('details') if isinstance(next_step.get('details'), dict) else {}
            if ev_details.get('needs_human_confirmation') and not any(
                s['tool_name'] == 'human_confirmation_gate' for s in steps
            ):
                gate_cap = registry.require('human_confirmation_gate')
                gate_sid = _next_replan_step_id(steps, 'human_gate')
                steps.append(
                    _make_step_record(
                        gate_sid,
                        gate_cap,
                        depends_on=[sid],
                        reason='证据智能研判发现未决确认冲突或未绑定锚点，动态增补作者人工确认关口。',
                        dynamically_added=True,
                        action_type='confirm_evidence_sufficiency',
                    )
                )
                replan_entry = {
                    'replan_id': f'replan_{len(replan_history) + 1}',
                    'trigger_step': sid,
                    'trigger_tool': tool_name,
                    'reason': '证据链研判需要作者确认证据充分性，动态增补 human_confirmation_gate。',
                    'added_steps': [gate_sid],
                    'added_tools': ['human_confirmation_gate'],
                    'skipped_steps': [],
                    'timestamp': _utc_now(),
                }
                replan_history.append(replan_entry)
                _log('dynamic_replan', **replan_entry)

        # 7. Optional pause_after_step breakpoint
        has_pending = any(s.get('status') == 'pending' for s in steps)
        if pause_after_step is not None and executed_this_call >= pause_after_step and has_pending:
            for rem in steps:
                if rem.get('status') == 'pending':
                    rem['status'] = 'paused'
            final_status = 'paused'
            final_pause_reason = 'pause_after_step'
            _log('paused_after_step', step_id=sid, executed_this_call=executed_this_call)
            break

        # Incremental SQLite WAL checkpoint after every completed step
        _persist('running', err=first_error)

    # Determine final run status
    if final_status is None:
        if any(s.get('status') == 'failed' for s in steps):
            final_status = 'failed'
        elif any(s.get('status') == 'awaiting_human' for s in steps):
            final_status = 'awaiting_human'
            final_pause_reason = 'human_checkpoint'
        elif any(s.get('status') == 'paused' for s in steps):
            final_status = 'paused'
        else:
            final_status = 'completed'

    _log('run_pass_finished', status=final_status, pause_reason=final_pause_reason)
    return _persist(final_status, pause_reason=final_pause_reason, err=first_error)


# =============================================================================
# Public API Functions
# =============================================================================
def create_and_run_v6_task(
    document: dict[str, Any],
    goal: str,
    *,
    project_id: str = '',
    budget: dict[str, Any] | None = None,
    allow_model: bool = False,
    pause_after_step: int | None = None,
    idempotency_key: str | None = None,
    force_new: bool = False,
    db_path: Path | str | None = None,
    inject_failure_step: Any = None,
    venue_target: str = '',
    baseline_document: dict[str, Any] | None = None,
    previous_document: dict[str, Any] | None = None,
    prior_anchors: list[dict[str, Any]] | None = None,
    rebuttal_text: str | list[Any] | dict[str, Any] | None = None,
    reviewer_comments: list[Any] | str | None = None,
    rail_probe: dict[str, Any] | None = None,
    extra_context: dict[str, Any] | None = None,
    extra_tools: list[str] | None = None,
    experience_store: Any = None,
) -> dict[str, Any]:
    """Create and execute a V6/V7 capability-planned agent run with SQLite WAL persistence."""
    validate_input(document)
    if not isinstance(goal, str) or not goal.strip():
        raise ValueError('任务目标 goal 不能为空。')
    goal_clean = goal.strip()
    if len(goal_clean) > 1000:
        raise ValueError('任务目标 goal 不能超过 1000 字。')
    if not isinstance(allow_model, bool):
        raise ValueError('allow_model 必须为布尔值。')
    if pause_after_step is not None:
        if isinstance(pause_after_step, bool) or not isinstance(pause_after_step, int) or pause_after_step < 1:
            raise ValueError('pause_after_step 必须为正整数或 None。')

    store = V6AgentRunStore(db_path)
    proj_id = str(project_id or '').strip()
    idem_key = str(idempotency_key).strip() if isinstance(idempotency_key, str) and idempotency_key.strip() else None

    # Idempotency guard: avoid creating duplicate runs for identical idempotency_key unless force_new=True.
    if idem_key and not force_new:
        existing = store.find_by_idempotency_key(idem_key, project_id=proj_id)
        if existing is not None:
            return existing

    internal_ctx = _merge_extra_context(
        venue_target=venue_target,
        baseline_document=baseline_document,
        previous_document=previous_document,
        prior_anchors=prior_anchors,
        rebuttal_text=rebuttal_text,
        reviewer_comments=reviewer_comments,
        rail_probe=rail_probe,
        extra_context=extra_context,
    )

    registry = get_default_registry()
    profile = analyze_document_profile(document)
    steps = _build_initial_steps(
        registry,
        goal_clean,
        document,
        allow_model=allow_model,
        venue_target=internal_ctx.get('venue_target', ''),
        baseline_document=internal_ctx.get('baseline_document'),
        previous_document=internal_ctx.get('previous_document'),
        prior_anchors=internal_ctx.get('prior_anchors'),
        rebuttal_text=internal_ctx.get('rebuttal_text'),
        reviewer_comments=internal_ctx.get('reviewer_comments'),
        rail_probe=internal_ctx.get('rail_probe'),
        extra_tools=extra_tools,
    )
    dag_check = registry.validate_dag(steps)
    if not dag_check['valid']:
        raise ValueError('初始执行 DAG 校验失败：' + '；'.join(dag_check['errors']))

    norm_budget = _normalize_budget(budget, allow_model=allow_model, step_count=len(steps))
    usage: dict[str, Any] = {
        'elapsed_ms': 0,
        'tool_calls': 0,
        'model_calls': 0,
        'retries': 0,
        'steps_completed': 0,
        'steps_total': len(steps),
        'steps_skipped': 0,
        'steps_failed': 0,
        'skipped_already_completed_count': 0,
        'tokens_reported': None,
    }
    replan_history: list[dict[str, Any]] = []
    checkpoints: list[dict[str, Any]] = []
    trace: list[dict[str, Any]] = [
        {
            'timestamp': _utc_now(),
            'event': 'run_created',
            'project_id': proj_id,
            'goal': goal_clean,
            'initial_tools': [s['tool_name'] for s in steps],
            'allow_model': allow_model,
            'idempotency_key': idem_key,
        }
    ]

    created = store.create_run(
        project_id=proj_id,
        goal=goal_clean,
        manuscript_title=profile['title'],
        status='running',
        idempotency_key=idem_key,
        allow_model=allow_model,
        budget=norm_budget,
        usage=usage,
        steps=steps,
        replan_history=replan_history,
        checkpoints=checkpoints,
        trace=trace,
        context=internal_ctx,
    )

    return _run_orchestrator_loop(
        store,
        registry,
        created['run_id'],
        document,
        goal=goal_clean,
        allow_model=allow_model,
        budget=norm_budget,
        usage=usage,
        steps=steps,
        replan_history=replan_history,
        checkpoints=checkpoints,
        trace=trace,
        internal_ctx=internal_ctx,
        pause_after_step=pause_after_step,
        is_resume=False,
        experience_store=experience_store,
        inject_failure_step=inject_failure_step,
    )


start_v6_task = create_and_run_v6_task


def resolve_checkpoint(
    run_id: str,
    checkpoint_id: str | None,
    decision: str,
    note: str = '',
    document: dict[str, Any] | None = None,
    *,
    db_path: Path | str | None = None,
    experience_store: Any = None,
) -> dict[str, Any]:
    """Record author HITL decision in audit trace and resume or halt/replan cleanly."""
    dec = str(decision or '').strip().lower()
    if dec not in ALLOWED_CHECKPOINT_DECISIONS:
        raise ValueError(f'无效审批决定：{decision}，仅支持 {ALLOWED_CHECKPOINT_DECISIONS}。')

    store = V6AgentRunStore(db_path)
    run = store.get_run(run_id, include_internal=True)
    if run is None:
        raise ValueError(f'运行记录不存在：{run_id}')
    if run['status'] == 'cancelled':
        raise ValueError('已取消的任务无法审批恢复。')

    checkpoints = copy.deepcopy(run['checkpoints'])
    steps = copy.deepcopy(run['steps'])
    replan_history = copy.deepcopy(run['replan_history'])
    trace = copy.deepcopy(run['trace'])
    budget = copy.deepcopy(run['budget'])
    usage = copy.deepcopy(run['usage'])
    internal_ctx = copy.deepcopy(run.get('_context') or {})

    target_cp = None
    for cp in checkpoints:
        if cp.get('status') != 'pending':
            continue
        if checkpoint_id is None or checkpoint_id == '' or cp.get('checkpoint_id') == checkpoint_id:
            target_cp = cp
            break

    if target_cp is None:
        raise ValueError(f'未找到待审批的人工关口（checkpoint_id={checkpoint_id or "auto"}）。')

    author_note = str(note or '').strip()[:1000]
    target_cp['decision'] = dec
    target_cp['author_note'] = author_note
    target_cp['resolved_at'] = _utc_now()

    gate_step = next((s for s in steps if s['step_id'] == target_cp['step_id']), None)

    if dec == 'approve':
        target_cp['status'] = 'approved'
        trace.append({
            'timestamp': _utc_now(),
            'event': 'checkpoint_resolved',
            'checkpoint_id': target_cp['checkpoint_id'],
            'step_id': target_cp['step_id'],
            'decision': 'approve',
            'author_note': author_note,
        })
        if gate_step is not None:
            gate_step['status'] = 'pending'  # Will finalize cleanly inside orchestrator loop
        if document is None:
            # No document supplied: mark gate completed immediately without re-running tools
            if gate_step is not None:
                gate_step['status'] = 'completed'
                gate_step['execution_count'] = int(gate_step.get('execution_count') or 0) + 1
                gate_step['executed_at'] = _utc_now()
                gate_step['summary'] = f"作者已批准关口 `{target_cp['checkpoint_id']}`。"
            remaining_pending = any(s.get('status') == 'pending' for s in steps)
            new_status = 'paused' if remaining_pending else 'completed'
            return store.update_run(
                run_id,
                status=new_status,
                pause_reason='awaiting_document_for_remaining_steps' if remaining_pending else None,
                steps=steps,
                checkpoints=checkpoints,
                trace=trace,
                usage=_recompute_usage(usage, steps),
                context=internal_ctx,
            )

        validate_input(document)
        return _run_orchestrator_loop(
            store,
            get_default_registry(),
            run_id,
            document,
            goal=run['goal'],
            allow_model=bool(run['allow_model']),
            budget=budget,
            usage=usage,
            steps=steps,
            replan_history=replan_history,
            checkpoints=checkpoints,
            trace=trace,
            internal_ctx=internal_ctx,
            is_resume=True,
            experience_store=experience_store,
        )

    if dec == 'reject':
        target_cp['status'] = 'rejected'
        skipped_ids: list[str] = []
        if gate_step is not None:
            gate_step['status'] = 'rejected'
            gate_step['summary'] = (
                f"作者已退回关口 `{target_cp['checkpoint_id']}`"
                + (f"（说明：{author_note}）" if author_note else '')
                + '，后续受控步骤已安全中止。'
            )
            gate_step['executed_at'] = _utc_now()
        for s in steps:
            if s.get('status') == 'pending':
                s['status'] = 'paused'
                skipped_ids.append(s['step_id'])
        replan_entry = {
            'replan_id': f'replan_{len(replan_history) + 1}',
            'trigger_step': target_cp['step_id'],
            'trigger_tool': 'human_confirmation_gate',
            'reason': f"作者退回人工关口 `{target_cp['checkpoint_id']}`（{author_note or '无补充备注'}），暂停后续步骤待重新规划。",
            'added_steps': [],
            'added_tools': [],
            'skipped_steps': skipped_ids,
            'timestamp': _utc_now(),
        }
        replan_history.append(replan_entry)
        trace.append({
            'timestamp': _utc_now(),
            'event': 'checkpoint_resolved',
            'checkpoint_id': target_cp['checkpoint_id'],
            'step_id': target_cp['step_id'],
            'decision': 'reject',
            'author_note': author_note,
        })
        return store.update_run(
            run_id,
            status='paused',
            pause_reason='checkpoint_rejected',
            steps=steps,
            replan_history=replan_history,
            checkpoints=checkpoints,
            trace=trace,
            usage=_recompute_usage(usage, steps),
            context=internal_ctx,
        )

    # dec == 'request_revision'
    target_cp['status'] = 'revision_requested'
    registry = get_default_registry()
    added_ids: list[str] = []
    added_tools: list[str] = []
    if gate_step is not None:
        gate_step['status'] = 'paused'
        gate_step['summary'] = f"作者要求修订后复核（{author_note or '待补证修订'}）。"
    if not any(s['tool_name'] == 'evidence_invalidation' for s in steps):
        inv_cap = registry.require('evidence_invalidation')
        inv_sid = _next_replan_step_id(steps, 'invalidation')
        root_sid = steps[0]['step_id'] if steps else None
        steps.append(
            _make_step_record(
                inv_sid,
                inv_cap,
                depends_on=[root_sid] if root_sid else [],
                reason='作者要求修订稿件，增补证据失效与依赖指纹追踪以便修订后精准复核。',
                dynamically_added=True,
            )
        )
        added_ids.append(inv_sid)
        added_tools.append('evidence_invalidation')
    replan_history.append({
        'replan_id': f'replan_{len(replan_history) + 1}',
        'trigger_step': target_cp['step_id'],
        'trigger_tool': 'human_confirmation_gate',
        'reason': f"作者选择「要求修订」（{author_note or '待作者修改稿件后复核'}），已保留已完成证据并暂停等待修订。",
        'added_steps': added_ids,
        'added_tools': added_tools,
        'skipped_steps': [],
        'timestamp': _utc_now(),
    })
    trace.append({
        'timestamp': _utc_now(),
        'event': 'checkpoint_resolved',
        'checkpoint_id': target_cp['checkpoint_id'],
        'step_id': target_cp['step_id'],
        'decision': 'request_revision',
        'author_note': author_note,
    })
    return store.update_run(
        run_id,
        status='paused',
        pause_reason='author_requested_revision',
        steps=steps,
        replan_history=replan_history,
        checkpoints=checkpoints,
        trace=trace,
        usage=_recompute_usage(usage, steps),
        context=internal_ctx,
    )


def resume_v6_task(
    run_id: str,
    document: dict[str, Any],
    *,
    decision: str | None = None,
    checkpoint_id: str | None = None,
    author_note: str = '',
    db_path: Path | str | None = None,
    budget: dict[str, Any] | None = None,
    pause_after_step: int | None = None,
    previous_document: dict[str, Any] | None = None,
    prior_anchors: list[dict[str, Any]] | None = None,
    rebuttal_text: str | list[Any] | dict[str, Any] | None = None,
    reviewer_comments: list[Any] | str | None = None,
    rail_probe: dict[str, Any] | None = None,
    extra_context: dict[str, Any] | None = None,
    experience_store: Any = None,
    inject_failure_step: Any = None,
) -> dict[str, Any]:
    """Resume an awaiting_human, paused, or failed V6/V7 run with zero recomputation of done steps."""
    store = V6AgentRunStore(db_path)
    run = store.get_run(run_id, include_internal=True)
    if run is None:
        raise ValueError(f'运行记录不存在：{run_id}')
    if run['status'] == 'cancelled':
        raise ValueError('已取消的任务无法恢复，请重新启动新任务。')
    if run['status'] == 'completed':
        return store.get_run(run_id, include_internal=False)  # type: ignore[return-value]

    if run['status'] == 'awaiting_human':
        if not decision:
            raise ValueError(
                '任务当前处于等待作者人工确认状态（awaiting_human），请显式提供 decision（approve / reject / request_revision）。'
            )
        return resolve_checkpoint(
            run_id,
            checkpoint_id,
            decision,
            note=author_note,
            document=document,
            db_path=db_path,
            experience_store=experience_store,
        )

    validate_input(document)
    steps = copy.deepcopy(run['steps'])
    replan_history = copy.deepcopy(run['replan_history'])
    checkpoints = copy.deepcopy(run['checkpoints'])
    trace = copy.deepcopy(run['trace'])
    usage = copy.deepcopy(run['usage'])
    internal_ctx = copy.deepcopy(run.get('_context') or {})
    merged_extra = _merge_extra_context(
        previous_document=previous_document,
        prior_anchors=prior_anchors,
        rebuttal_text=rebuttal_text,
        reviewer_comments=reviewer_comments,
        rail_probe=rail_probe,
        extra_context=extra_context,
    )
    for k, v in merged_extra.items():
        if k == 'venue_target' and not v:
            continue
        internal_ctx[k] = v
    norm_budget = copy.deepcopy(run['budget'])
    if isinstance(budget, dict):
        merged = {**norm_budget, **budget}
        norm_budget = _normalize_budget(
            merged,
            allow_model=bool(run['allow_model']),
            step_count=len(steps),
        )

    trace.append({
        'timestamp': _utc_now(),
        'event': 'run_resumed',
        'previous_status': run['status'],
        'author_note': str(author_note or '').strip()[:500],
    })

    return _run_orchestrator_loop(
        store,
        get_default_registry(),
        run_id,
        document,
        goal=run['goal'],
        allow_model=bool(run['allow_model']),
        budget=norm_budget,
        usage=usage,
        steps=steps,
        replan_history=replan_history,
        checkpoints=checkpoints,
        trace=trace,
        internal_ctx=internal_ctx,
        pause_after_step=pause_after_step,
        is_resume=True,
        experience_store=experience_store,
        inject_failure_step=inject_failure_step,
    )


def replan_v6_task(
    run_id: str,
    document: dict[str, Any],
    *,
    new_goal: str = '',
    extra_tools: list[str] | None = None,
    db_path: Path | str | None = None,
    allow_model: bool | None = None,
    budget: dict[str, Any] | None = None,
    experience_store: Any = None,
) -> dict[str, Any]:
    """Manually replan an existing V6 run without recomputing already-completed idempotent steps."""
    validate_input(document)
    store = V6AgentRunStore(db_path)
    run = store.get_run(run_id, include_internal=True)
    if run is None:
        raise ValueError(f'运行记录不存在：{run_id}')
    if run['status'] == 'cancelled':
        raise ValueError('已取消的任务无法重规划，请创建新任务。')

    registry = get_default_registry()
    eff_goal = str(new_goal or '').strip() or run['goal']
    if len(eff_goal) > 1000:
        raise ValueError('重规划目标不能超过 1000 字。')
    eff_allow_model = bool(run['allow_model']) if allow_model is None else bool(allow_model)

    steps = copy.deepcopy(run['steps'])
    replan_history = copy.deepcopy(run['replan_history'])
    checkpoints = copy.deepcopy(run['checkpoints'])
    trace = copy.deepcopy(run['trace'])
    usage = copy.deepcopy(run['usage'])
    internal_ctx = copy.deepcopy(run.get('_context') or {})

    selected = registry.select_tools_for_goal(
        eff_goal,
        {'document': document, 'allow_model': eff_allow_model},
        extra_tools=extra_tools,
    )

    existing_by_tool = {s['tool_name']: s for s in steps}
    root_sid = steps[0]['step_id'] if steps else None
    added_step_ids: list[str] = []
    added_tools: list[str] = []

    for item in selected:
        tname = item['tool_name']
        if tname in existing_by_tool:
            # Keep completed steps untouched; reopen failed/rejected/paused steps if re-requested.
            st = existing_by_tool[tname]
            if st.get('status') in ('failed', 'rejected', 'paused', 'skipped_dependency'):
                st['status'] = 'pending'
                st['error'] = None
            continue
        cap = registry.require(tname)
        new_sid = _next_replan_step_id(steps, tname[:12])
        deps = [
            existing_by_tool[d]['step_id']
            for d in item['depends_on_tools']
            if d in existing_by_tool
        ]
        if not deps and root_sid and tname != 'deterministic_audit':
            deps = [root_sid]
        new_step = _make_step_record(
            new_sid,
            cap,
            depends_on=deps,
            reason=f'手动动态重规划增补：{item["reason"]}',
            dynamically_added=True,
        )
        steps.append(new_step)
        existing_by_tool[tname] = new_step
        added_step_ids.append(new_sid)
        added_tools.append(tname)

    dag = registry.validate_dag(steps)
    if not dag['valid']:
        raise ValueError('重规划后的 DAG 校验失败：' + '；'.join(dag['errors']))

    replan_entry = {
        'replan_id': f'replan_{len(replan_history) + 1}',
        'trigger_step': 'manual_replan',
        'trigger_tool': 'author',
        'reason': (
            f"作者触发手动重规划（目标：{eff_goal[:120]}），"
            f"新增工具：[{', '.join(added_tools) or '无（沿用并续跑未完成步骤）'}]，保留已完成步骤零重算。"
        ),
        'added_steps': added_step_ids,
        'added_tools': added_tools,
        'skipped_steps': [],
        'timestamp': _utc_now(),
    }
    replan_history.append(replan_entry)
    trace.append({'timestamp': _utc_now(), 'event': 'manual_replan', **replan_entry})

    merged_budget = {**run['budget'], **(budget if isinstance(budget, dict) else {})}
    # Ensure budget has headroom for newly added steps if caller didn't override max_tool_calls.
    if budget is None and added_step_ids:
        merged_budget['max_tool_calls'] = max(
            int(merged_budget.get('max_tool_calls') or 12),
            int(usage.get('tool_calls') or 0) + len(added_step_ids) + 4,
        )
    norm_budget = _normalize_budget(
        merged_budget,
        allow_model=eff_allow_model,
        step_count=len(steps),
    )

    return _run_orchestrator_loop(
        store,
        registry,
        run_id,
        document,
        goal=eff_goal,
        allow_model=eff_allow_model,
        budget=norm_budget,
        usage=usage,
        steps=steps,
        replan_history=replan_history,
        checkpoints=checkpoints,
        trace=trace,
        internal_ctx=internal_ctx,
        is_resume=True,
        experience_store=experience_store,
    )


def cancel_v6_task(
    run_id: str,
    *,
    reason: str = '',
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Cancel a non-completed V6 run cleanly while preserving completed read-only evidence."""
    store = V6AgentRunStore(db_path)
    run = store.get_run(run_id, include_internal=True)
    if run is None:
        raise ValueError(f'运行记录不存在：{run_id}')
    if run['status'] == 'completed':
        raise ValueError('已完成的运行记录为只读审计档案，不能取消。')
    if run['status'] == 'cancelled':
        return store.get_run(run_id, include_internal=False)  # type: ignore[return-value]

    steps = copy.deepcopy(run['steps'])
    checkpoints = copy.deepcopy(run['checkpoints'])
    trace = copy.deepcopy(run['trace'])
    usage = copy.deepcopy(run['usage'])
    internal_ctx = copy.deepcopy(run.get('_context') or {})

    cancel_reason = str(reason or '').strip()[:500] or '作者主动取消任务'
    cancelled_steps: list[str] = []
    for s in steps:
        if s.get('status') in ('pending', 'running', 'paused', 'awaiting_human'):
            s['status'] = 'cancelled'
            cancelled_steps.append(s['step_id'])
    for cp in checkpoints:
        if cp.get('status') == 'pending':
            cp['status'] = 'cancelled'
            cp['resolved_at'] = _utc_now()
            cp['author_note'] = cancel_reason

    trace.append({
        'timestamp': _utc_now(),
        'event': 'run_cancelled',
        'reason': cancel_reason,
        'cancelled_steps': cancelled_steps,
    })

    return store.update_run(
        run_id,
        status='cancelled',
        pause_reason=cancel_reason,
        steps=steps,
        checkpoints=checkpoints,
        trace=trace,
        usage=_recompute_usage(usage, steps),
        context=internal_ctx,
    )


def list_v6_tasks(
    *,
    project_id: str | None = None,
    status: str | None = None,
    limit: int = 40,
    db_path: Path | str | None = None,
) -> list[dict[str, Any]]:
    """List persisted V6 agent runs filtered by optional project_id and status."""
    store = V6AgentRunStore(db_path)
    return store.list_runs(project_id=project_id, status=status, limit=limit)


def get_v6_task(
    run_id: str,
    *,
    db_path: Path | str | None = None,
) -> dict[str, Any] | None:
    """Retrieve a single V6 agent run snapshot from SQLite WAL."""
    store = V6AgentRunStore(db_path)
    return store.get_run(run_id, include_internal=False)
