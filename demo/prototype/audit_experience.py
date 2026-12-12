# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Auditable local experience memory & human-gated openJiuwen self-evolution loop.

Stores author-reviewed audit lessons (e.g., scale modifiers such as CASIMIR's
large/small test split) in SQLite and compiles approved lessons into the agent's
system prompt via openjiuwen.core.operator.LLMCallOperator. Evolution proposals
NEVER activate silently — every proposal requires explicit human approval and
supports one-click rollback.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from uuid import uuid4

VALID_CATEGORIES = ('false_positive_pattern', 'domain_convention', 'revision_playbook')
VALID_PROPOSAL_KINDS = ('prompt_refinement', 'qualifier_glossary')
VALID_DECISIONS = {'approve': 'approved', 'reject': 'rejected', 'rollback': 'rolled_back'}

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / '.local' / 'experience.sqlite3'


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class AuditExperienceStore:
    """SQLite store for inspectable audit experiences and evolution proposals."""

    def __init__(self, db_path: Path | str | None = None):
        self.path = Path(db_path or DEFAULT_DB_PATH).resolve()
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
            conn.execute('CREATE TABLE IF NOT EXISTS investigation_receipts '
                         '(id TEXT PRIMARY KEY, chain_head TEXT NOT NULL, counters TEXT NOT NULL)')
            conn.execute(
                """CREATE TABLE IF NOT EXISTS experiences (
                    id TEXT PRIMARY KEY,
                    category TEXT NOT NULL,
                    title TEXT NOT NULL,
                    pattern_text TEXT NOT NULL,
                    guidance TEXT NOT NULL,
                    source_finding_id TEXT,
                    status TEXT NOT NULL DEFAULT 'approved',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )"""
            )
            conn.execute(
                """CREATE TABLE IF NOT EXISTS evolution_proposals (
                    id TEXT PRIMARY KEY,
                    kind TEXT NOT NULL,
                    title TEXT NOT NULL,
                    rationale TEXT NOT NULL,
                    before_snippet TEXT NOT NULL,
                    after_snippet TEXT NOT NULL,
                    trigger_metrics_json TEXT NOT NULL,
                    operator_id TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    created_at TEXT NOT NULL,
                    decided_at TEXT
                )"""
            )

    @staticmethod
    def _row_to_exp(row: sqlite3.Row) -> dict:
        return dict(row)

    @staticmethod
    def _row_to_proposal(row: sqlite3.Row) -> dict:
        data = dict(row)
        try:
            data['trigger_metrics'] = json.loads(data.pop('trigger_metrics_json') or '{}')
        except ValueError:
            data['trigger_metrics'] = {}
        return data

    def list_experiences(self, status: str | None = None) -> list[dict]:
        with self._connect() as conn:
            if status:
                rows = conn.execute(
                    'SELECT * FROM experiences WHERE status = ? ORDER BY updated_at DESC',
                    (status,),
                ).fetchall()
            else:
                rows = conn.execute('SELECT * FROM experiences ORDER BY updated_at DESC').fetchall()
        return [self._row_to_exp(r) for r in rows]

    def search_experiences(self, keyword: str = '') -> list[dict]:
        items = self.list_experiences(status='approved')
        q = (keyword or '').strip().lower()
        if not q:
            return items[:12]
        matched = [
            item for item in items
            if q in item['title'].lower() or q in item['pattern_text'].lower() or q in item['guidance'].lower()
        ]
        return matched[:12] if matched else items[:6]

    def add_experience(
        self,
        category: str,
        title: str,
        pattern_text: str,
        guidance: str,
        *,
        source_finding_id: str | None = None,
    ) -> dict:
        if category not in VALID_CATEGORIES:
            raise ValueError('经验类别仅支持 false_positive_pattern、domain_convention 或 revision_playbook。')
        title = str(title or '').strip()
        pattern_text = str(pattern_text or '').strip()
        guidance = str(guidance or '').strip()
        if not (1 <= len(title) <= 120) or not (1 <= len(pattern_text) <= 800) or not (1 <= len(guidance) <= 800):
            raise ValueError('经验标题、模式片段与核查指引不能为空且须在长度限制内。')
        exp_id = 'exp_' + uuid4().hex[:12]
        now = _utc_now()
        with self._connect() as conn:
            conn.execute(
                """INSERT INTO experiences
                   (id, category, title, pattern_text, guidance, source_finding_id, status, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, 'approved', ?, ?)""",
                (exp_id, category, title, pattern_text, guidance,
                 str(source_finding_id)[:128] if source_finding_id else None, now, now),
            )
            row = conn.execute('SELECT * FROM experiences WHERE id = ?', (exp_id,)).fetchone()
        return self._row_to_exp(row)

    def delete_experience(self, exp_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute('DELETE FROM experiences WHERE id = ?', (str(exp_id or ''),))
            return cur.rowcount > 0

    def record_investigation(self, chain_head, audit):
        counters = {key: audit[key] for key in ('citations_checked', 'citations_verified', 'citations_rejected',
                    'authority_violations', 'tool_calls') if type(audit.get(key)) is int}
        receipt = uuid4().hex
        with self._connect() as conn:
            conn.execute('INSERT INTO investigation_receipts VALUES (?,?,?)', (receipt, chain_head, json.dumps(counters)))
            conn.execute('DELETE FROM investigation_receipts WHERE rowid NOT IN '
                         '(SELECT rowid FROM investigation_receipts ORDER BY rowid DESC LIMIT 128)')
        return receipt

    def investigation_counters(self, receipt):
        with self._connect() as conn:
            row = conn.execute('SELECT chain_head,counters FROM investigation_receipts WHERE id=?', (receipt,)).fetchone()
        if row is None:
            raise ValueError('调查记录已过期，请重新调查或只使用本机经验。')
        return {**json.loads(row['counters']), 'investigation_id': receipt, 'chain_head': row['chain_head']}

    def list_proposals(self) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute('SELECT * FROM evolution_proposals ORDER BY created_at DESC').fetchall()
        return [self._row_to_proposal(r) for r in rows]

    def create_evolution_proposal(
        self,
        kind: str,
        title: str,
        rationale: str,
        before_snippet: str,
        after_snippet: str,
        *,
        trigger_metrics: dict | None = None,
        operator_id: str = 'react_llm',
    ) -> dict:
        if kind not in VALID_PROPOSAL_KINDS:
            raise ValueError('演进提案类型无效。')
        prop_id = 'evo_' + uuid4().hex[:12]
        now = _utc_now()
        with self._connect() as conn:
            conn.execute(
                """INSERT INTO evolution_proposals
                   (id, kind, title, rationale, before_snippet, after_snippet, trigger_metrics_json, operator_id, status, created_at, decided_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, NULL)""",
                (
                    prop_id,
                    kind,
                    str(title).strip()[:160],
                    str(rationale).strip()[:1000],
                    str(before_snippet),
                    str(after_snippet),
                    json.dumps(trigger_metrics or {}, ensure_ascii=False),
                    str(operator_id)[:64],
                    now,
                ),
            )
            row = conn.execute('SELECT * FROM evolution_proposals WHERE id = ?', (prop_id,)).fetchone()
        return self._row_to_proposal(row)

    def decide_proposal(self, proposal_id: str, decision: str) -> dict:
        if decision not in VALID_DECISIONS:
            raise ValueError('审签动作仅支持 approve、reject 或 rollback。')
        target_status = VALID_DECISIONS[decision]
        now = _utc_now()
        with self._connect() as conn:
            conn.execute('BEGIN IMMEDIATE')
            row = conn.execute('SELECT * FROM evolution_proposals WHERE id = ?', (str(proposal_id or ''),)).fetchone()
            if row is None:
                raise ValueError('找不到对应的演进提案。')
            if row['status'] == target_status:
                return self._row_to_proposal(row)
            if row['status'] != ('approved' if decision == 'rollback' else 'pending'):
                raise ValueError('提案状态已经改变，请刷新后查看最新的人工审签决定。')
            conn.execute(
                'UPDATE evolution_proposals SET status = ?, decided_at = ? WHERE id = ?',
                (target_status, now, proposal_id),
            )
            updated = conn.execute('SELECT * FROM evolution_proposals WHERE id = ?', (proposal_id,)).fetchone()
        return self._row_to_proposal(updated)

    def active_prompt_addendum(self) -> tuple[str, int]:
        """Return only explicitly human-approved evolution addenda and active version count."""
        approved = [p for p in self.list_proposals() if p['status'] == 'approved']
        if not approved:
            return '', 0
        blocks = []
        for idx, prop in enumerate(reversed(approved), start=1):
            blocks.append(f"[已人工签核演进 #{idx} · {prop['title']}]\n{prop['after_snippet']}")
        return '\n\n'.join(blocks), len(approved)

    def snapshot(self) -> dict:
        addendum, version = self.active_prompt_addendum()
        return {
            'experiences': self.list_experiences(),
            'proposals': self.list_proposals(),
            'active_evolution_version': version,
            'active_addendum_preview': addendum,
        }


def build_evolved_prompt_via_operator(base_prompt: str, store: AuditExperienceStore) -> tuple[str, dict]:
    """Apply approved evolution addenda through openjiuwen.core.operator.LLMCallOperator."""
    from openjiuwen.core.operator.llm_call import LLMCallOperator

    addendum, version = store.active_prompt_addendum()
    synced = {'prompt': base_prompt}

    def _on_update(target: str, value) -> None:
        if target == 'system_prompt':
            synced['prompt'] = value

    operator = LLMCallOperator(
        system_prompt=base_prompt,
        user_prompt='{{query}}',
        freeze_system_prompt=False,
        freeze_user_prompt=True,
        operator_id='react_llm',
        on_parameter_updated=_on_update,
    )
    if addendum:
        evolved_text = f"{base_prompt.rstrip()}\n\n【经作者人工签核的审稿演进经验 v{version}】\n{addendum}"
        operator.set_parameter('system_prompt', evolved_text)
    return synced['prompt'], {
        'engine': 'openjiuwen.core.operator.LLMCallOperator',
        'operator_id': operator.operator_id,
        'evolution_version': version,
        'approved_experiences': len(store.list_experiences(status='approved')),
    }


def generate_evolution_proposal(
    store: AuditExperienceStore,
    *,
    rail_stats: dict | None = None,
    client=None,
) -> dict:
    """Synthesize a pending human-reviewable evolution proposal from experiences & rail telemetry."""
    experiences = store.list_experiences(status='approved')
    current_addendum, version = store.active_prompt_addendum()
    before_snippet = current_addendum or '（当前为基线提示词，尚未启用人工签核演进规则）'

    lines = []
    if experiences:
        for exp in experiences[:8]:
            lines.append(f"- [{exp['category']}] {exp['title']}：{exp['guidance']}（样例片段：{exp['pattern_text'][:90]}）")
    else:
        lines.append('- 尚未沉淀具体误报样例；建议加强跨段数值限定词（如 large/small 子集、dev/test 划分）的逐字核对提示。')

    stats = dict(rail_stats or {})
    rejected = int(stats.get('citations_rejected', 0) or 0)
    if rejected > 0:
        lines.append(f'- [护栏轨迹反馈] 近期有 {rejected} 条候选引文未通过逐字证据闸门，回答前必须先调用 inspect_manuscript_span 复制原文精确子串。')

    candidate_after = '\n'.join(lines)
    rationale = (
        f'基于本机 {len(experiences)} 条已沉淀经验与护栏执行统计生成（当前版本 v{version}）。'
        '提案处于 pending 状态，需作者审阅 Diff 并点击「批准生效」后才会通过 openJiuwen LLMCallOperator 注入调查 Agent。'
    )
    if client is not None:
        try:
            resp = client(
                '你是科研审稿 Agent 演进助手。请将用户给出的经验条目精炼为 3-5 条简洁、可核查的中文系统提示约束，不编造新规则。',
                json.dumps({'experiences': experiences[:8], 'rail_stats': stats}, ensure_ascii=False),
            )
            if isinstance(resp, dict) and isinstance(resp.get('text'), str) and resp['text'].strip():
                candidate_after = resp['text'].strip()[:1800]
                rationale += f"（由 {resp.get('model') or '已配置模型'} 辅助提炼）"
        except Exception:
            pass  # Graceful deterministic fallback; never fail evolution synthesis.

    kind = 'qualifier_glossary' if any(e['category'] == 'false_positive_pattern' for e in experiences) else 'prompt_refinement'
    title = f'审稿调查提示演进草案 v{version + 1}'
    return store.create_evolution_proposal(
        kind=kind,
        title=title,
        rationale=rationale,
        before_snippet=before_snippet,
        after_snippet=candidate_after,
        trigger_metrics={'experience_count': len(experiences), **stats},
        operator_id='react_llm',
    )
