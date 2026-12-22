# Copyright (c) 2026 LunHeng. Apache-2.0.
"""V8 Round 2 Direction F Backend — Ticket V2 Lifecycle Engine & Scientific Issue Hub.

Implements an 11-state finite state machine for scientific issue tickets backed by
a persistent SQLite WAL store (`demo/.local/v8_workspace_v2.sqlite3`, overridable
via `db_path`), strictly isolated by `project_id`, with an immutable append-only
SHA-256 hash-chained `ticket_audit_log` enforced by SQLite BEFORE UPDATE / BEFORE
DELETE triggers.

Hard Scientific Credibility Invariants (enforced in code, never bypassable):
  1. Model/Agent/System NEVER closes a ticket:
     Any attempt by `actor in ('model', 'agent', 'system')` to enter `Resolved`,
     `Rejected with Evidence`, or `Deferred` raises `EpistemicPermissionError`
     (subclass of `PermissionError`).
  2. Strict 11-State Finite State Machine (`TICKET_STATES_V2` & `ALLOWED_TRANSITIONS_V2`):
     Illegal jumps (e.g., `Detected -> Resolved`, `Awaiting Author -> Resolved`,
     `Revision Submitted -> Resolved`) raise `InvalidTransitionError` (subclass of
     `ValueError`).
  3. Verbal-only author explanations CANNOT close evidence-required tickets:
     For tickets with `evidence_verification_required=True`, entering `Resolved`
     strictly requires a real `recheck_receipt` with `passed is True` AND
     `evidence_verified is True` AND explicit `author_confirmed is True`.
  4. `Rejected with Evidence` requires `actor == 'author'` AND non-empty
     substantive `rejection_evidence`.
  5. Safe reversible undo (`undo_last_transition`):
     Only permitted on safe non-finalized reversible transitions, appends a
     compensating audit entry (never mutates/deletes audit history), and refuses
     finalized `Resolved` tickets (which must be reopened explicitly to `Rechecking`).

100% local deterministic engine (0 LLM calls, 0 external network calls).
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
from typing import Any, Callable
from uuid import uuid4

SCHEMA_TICKET_V2 = 'lunheng.ticket-workflow.v8'
DEFAULT_V8_DB_PATH = Path(__file__).resolve().parent.parent / '.local' / 'v8_workspace_v2.sqlite3'

# Exact 11-state canonical finite state machine
TICKET_STATES_V2: tuple[str, ...] = (
    'Detected',
    'Evidence Pending',
    'Under Review',
    'Counter Review',
    'Awaiting Author',
    'Revision Submitted',
    'Rechecking',
    'Resolved',
    'Unresolved',
    'Rejected with Evidence',
    'Deferred',
)

STATE_INDEX_V2: dict[str, int] = {state: idx for idx, state in enumerate(TICKET_STATES_V2)}

STATE_LABELS_ZH: dict[str, str] = {
    'Detected': '已检出',
    'Evidence Pending': '待补充证据',
    'Under Review': '审查中',
    'Counter Review': '独立反方审查',
    'Awaiting Author': '待作者处理',
    'Revision Submitted': '修订已提交',
    'Rechecking': '定向复核中',
    'Resolved': '已解决',
    'Unresolved': '未解决',
    'Rejected with Evidence': '附证据驳回',
    'Deferred': '已暂缓',
}

RISK_LEVELS_V2: tuple[str, ...] = ('critical', 'high', 'medium', 'low')
RISK_RANK_V2: dict[str, int] = {'critical': 0, 'high': 1, 'medium': 2, 'low': 3}

VALID_ACTORS_V2: tuple[str, ...] = ('author', 'reviewer', 'model', 'agent', 'system')
NON_CLOSING_ACTORS: frozenset[str] = frozenset({'model', 'agent', 'system'})
FINALIZING_STATES: frozenset[str] = frozenset({'Resolved', 'Rejected with Evidence', 'Deferred'})
INITIAL_CREATE_STATES: frozenset[str] = frozenset({
    'Detected',
    'Evidence Pending',
    'Under Review',
    'Counter Review',
    'Awaiting Author',
})

# Strict Legal Transition Matrix — arbitrary shortcuts are forbidden!
ALLOWED_TRANSITIONS_V2: dict[str, tuple[str, ...]] = {
    'Detected': ('Evidence Pending', 'Under Review'),
    'Evidence Pending': ('Under Review', 'Awaiting Author', 'Deferred'),
    'Under Review': ('Evidence Pending', 'Counter Review', 'Awaiting Author', 'Deferred'),
    'Counter Review': ('Under Review', 'Evidence Pending', 'Awaiting Author'),
    'Awaiting Author': (
        'Revision Submitted',
        'Rejected with Evidence',
        'Deferred',
        'Unresolved',
        'Evidence Pending',
        'Under Review',
    ),
    'Revision Submitted': ('Rechecking', 'Awaiting Author', 'Unresolved'),
    'Rechecking': ('Resolved', 'Unresolved', 'Awaiting Author', 'Evidence Pending', 'Counter Review'),
    'Resolved': ('Rechecking', 'Unresolved'),
    'Unresolved': (
        'Awaiting Author',
        'Revision Submitted',
        'Evidence Pending',
        'Under Review',
        'Counter Review',
        'Deferred',
        'Rejected with Evidence',
    ),
    'Rejected with Evidence': ('Under Review', 'Counter Review', 'Awaiting Author'),
    'Deferred': ('Awaiting Author', 'Under Review', 'Evidence Pending'),
}

# Safe reversible transitions `(previous_from_status, current_to_status)` that
# may be compensated via `undo_last_transition`. Finalized `Resolved` tickets
# are NEVER in this set.
SAFE_REVERSIBLE_TRANSITIONS_V2: frozenset[tuple[str, str]] = frozenset({
    ('Awaiting Author', 'Deferred'),
    ('Under Review', 'Deferred'),
    ('Evidence Pending', 'Deferred'),
    ('Evidence Pending', 'Under Review'),
    ('Under Review', 'Awaiting Author'),
    ('Evidence Pending', 'Awaiting Author'),
    ('Under Review', 'Counter Review'),
    ('Awaiting Author', 'Revision Submitted'),
    ('Awaiting Author', 'Rejected with Evidence'),
})

SECTION_ORDER_V2: dict[str, int] = {
    'title': 0,
    'abstract': 1,
    'introduction': 2,
    'related work': 3,
    'background': 3,
    'methods': 4,
    'methodology': 4,
    'materials and methods': 4,
    'experimental design': 4,
    'experiments': 5,
    'results': 6,
    'tables': 7,
    'figures': 7,
    'discussion': 8,
    'limitations': 9,
    'conclusion': 10,
    'conclusions': 10,
    'references': 11,
    'supplementary': 12,
    'appendix': 12,
    'general': 99,
}

HONESTY_NOTICE_V2 = (
    '工单 V2 生命周期引擎严格执行 11 态有限状态机与硬性科研可信度门禁：'
    '模型/Agent/系统永不可关闭工单（不可进入 Resolved / Rejected with Evidence / Deferred）；'
    '需要证据核验的工单严禁仅凭口头文字说明关闭，必须通过真实定向复核回执且经作者本人明确确认；'
    '所有状态变更写入只追加、不可篡改的 SHA-256 哈希链审计日志。'
)


# ---------------------------------------------------------------------------
# Custom Exceptions
# ---------------------------------------------------------------------------

class InvalidTransitionError(ValueError):
    """Raised when a state transition violates the 11-state ALLOWED_TRANSITIONS_V2 matrix."""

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


class EpistemicPermissionError(PermissionError):
    """Raised when a non-author/model/agent/system actor attempts a restricted closure action."""

    def __init__(
        self,
        message: str,
        *,
        actor: str = '',
        target_status: str = '',
        code: str = 'epistemic_permission_denied',
    ) -> None:
        super().__init__(message)
        self.actor = actor
        self.target_status = target_status
        self.code = code


class EvidenceRequiredError(ValueError):
    """Raised when closing or rejecting a ticket lacks required verified evidence or author confirmation."""

    def __init__(
        self,
        message: str,
        *,
        ticket_id: str = '',
        missing_requirements: list[str] | None = None,
    ) -> None:
        super().__init__(message)
        self.ticket_id = ticket_id
        self.missing_requirements = list(missing_requirements or [])


class UnsafeUndoError(ValueError):
    """Raised when attempting to undo a finalized or non-reversible ticket transition."""


# ---------------------------------------------------------------------------
# Internal Helpers
# ---------------------------------------------------------------------------

_RE_EN_TOKEN = re.compile(r'[a-z0-9]+(?:[._-][a-z0-9]+)*')
_RE_CJK_CHAR = re.compile(r'[\u4e00-\u9fff]')
_RE_STOPWORDS = frozenset({
    'the', 'and', 'for', 'with', 'that', 'this', 'from', 'are', 'was', 'were',
    'has', 'have', 'had', 'not', 'but', 'into', 'onto', 'over', 'under', 'only',
    'in', 'on', 'of', 'to', 'by', 'at', 'as', 'is', 'be', 'or', 'an', 'a',
})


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
        val = json.loads(raw)
        if default is None:
            return val
        return val if isinstance(val, type(default)) else default
    except ValueError:
        return default


def _require_project_id(project_id: Any) -> str:
    pid = str(project_id if project_id is not None else '').strip()
    if not pid:
        raise ValueError('project_id 不能为空，工单数据严格按项目隔离。')
    if len(pid) > 128:
        raise ValueError('project_id 长度不能超过 128 个字符。')
    return pid


def _normalize_risk_level(raw: Any) -> str:
    text = str(raw or 'medium').strip().lower()
    mapping = {
        'critical': 'critical',
        'blocker': 'critical',
        'blocking': 'critical',
        'p0': 'critical',
        'severe': 'critical',
        'high': 'high',
        'major': 'high',
        'p1': 'high',
        'error': 'high',
        'medium': 'medium',
        'moderate': 'medium',
        'minor': 'medium',
        'warning': 'medium',
        'p2': 'medium',
        'low': 'low',
        'info': 'low',
        'suggestion': 'low',
        'p3': 'low',
    }
    if text in mapping:
        return mapping[text]
    raise ValueError(f'无效的风险等级 risk_level={raw!r}，仅支持 {RISK_LEVELS_V2}。')


def _normalize_actor(raw: Any) -> str:
    actor = str(raw or '').strip().lower()
    if actor not in VALID_ACTORS_V2:
        raise ValueError(f'无效的操作角色 actor={raw!r}，仅支持 {VALID_ACTORS_V2}。')
    return actor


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
    for item in items:
        s = str(item or '').strip()
        if s and s not in seen:
            seen.add(s)
            out.append(s)
    return out


def _normalize_item_list(values: Any) -> list[Any]:
    if values is None:
        return []
    if isinstance(values, list):
        return list(values)
    if isinstance(values, tuple):
        return list(values)
    return [values]


def _has_substantive_evidence(evidence: Any) -> bool:
    if evidence is None:
        return False
    if isinstance(evidence, str):
        return bool(evidence.strip())
    if isinstance(evidence, dict):
        if not evidence:
            return False
        for v in evidence.values():
            if _has_substantive_evidence(v):
                return True
        return False
    if isinstance(evidence, (list, tuple, set)):
        return any(_has_substantive_evidence(item) for item in evidence)
    if isinstance(evidence, bool):
        return False
    return bool(str(evidence).strip())


def _tokenize_for_similarity(text: str) -> set[str]:
    lowered = str(text or '').lower()
    tokens: set[str] = set()
    for tok in _RE_EN_TOKEN.findall(lowered):
        if len(tok) >= 2 and tok not in _RE_STOPWORDS:
            tokens.add(tok)
    cjk_chars = _RE_CJK_CHAR.findall(lowered)
    if len(cjk_chars) == 1:
        tokens.add(cjk_chars[0])
    elif len(cjk_chars) >= 2:
        for i in range(len(cjk_chars) - 1):
            tokens.add(cjk_chars[i] + cjk_chars[i + 1])
    return tokens


def _jaccard_similarity(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    inter = len(a & b)
    if inter == 0:
        return 0.0
    union = len(a | b)
    return inter / union if union else 0.0


def _extract_rule_family(triggered_rules: list[str]) -> str:
    if not triggered_rules:
        return ''
    first = str(triggered_rules[0]).strip().upper()
    for sep in (':', '-', '_', '.'):
        if sep in first:
            head = first.split(sep, 1)[0].strip()
            if len(head) >= 2:
                return head
    return first[:16]


def _section_sort_key(section: str) -> tuple[int, str]:
    norm = str(section or '').strip().lower()
    if norm in SECTION_ORDER_V2:
        return (SECTION_ORDER_V2[norm], norm)
    for key, rank in SECTION_ORDER_V2.items():
        if key != 'general' and key in norm:
            return (rank, norm)
    zh_map = {
        '摘要': 1, '引言': 2, '绪论': 2, '背景': 3, '相关工作': 3,
        '方法': 4, '实验设计': 4, '实验': 5, '结果': 6, '图表': 7,
        '讨论': 8, '局限': 9, '结论': 10, '参考文献': 11, '附录': 12,
    }
    for k, rank in zh_map.items():
        if k in norm:
            return (rank, norm)
    return (50, norm)


def _compute_revision_diff(original_text: str, revised_text: str) -> dict[str, Any]:
    orig = str(original_text or '')
    rev = str(revised_text or '')
    orig_lines = orig.splitlines()
    rev_lines = rev.splitlines()
    unified = list(
        difflib.unified_diff(
            orig_lines,
            rev_lines,
            fromfile='original',
            tofile='revised',
            lineterm='',
        )
    )
    orig_words = re.findall(r'[\u4e00-\u9fff]|[A-Za-z0-9_.-]+|[^\s\w]', orig)
    rev_words = re.findall(r'[\u4e00-\u9fff]|[A-Za-z0-9_.-]+|[^\s\w]', rev)
    matcher = difflib.SequenceMatcher(None, orig_words, rev_words)
    word_ops: list[dict[str, Any]] = []
    added_tokens: list[str] = []
    removed_tokens: list[str] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == 'equal':
            continue
        old_chunk = ' '.join(orig_words[i1:i2])
        new_chunk = ' '.join(rev_words[j1:j2])
        word_ops.append({
            'op': tag,
            'original': old_chunk,
            'revised': new_chunk,
        })
        if tag in ('insert', 'replace'):
            added_tokens.extend(rev_words[j1:j2])
        if tag in ('delete', 'replace'):
            removed_tokens.extend(orig_words[i1:i2])

    norm_orig = re.sub(r'\s+', ' ', orig).strip()
    norm_rev = re.sub(r'\s+', ' ', rev).strip()
    has_text_change = bool(norm_rev and norm_rev != norm_orig)
    similarity = round(matcher.ratio(), 4)
    return {
        'has_text_change': has_text_change,
        'original_sha256': _sha256_text(orig),
        'revised_sha256': _sha256_text(rev),
        'similarity_ratio': similarity,
        'change_ratio': round(1.0 - similarity, 4),
        'unified_diff': unified,
        'word_diff': word_ops,
        'added_token_count': len(added_tokens),
        'removed_token_count': len(removed_tokens),
        'added_tokens_sample': added_tokens[:24],
        'removed_tokens_sample': removed_tokens[:24],
    }


def _default_deterministic_recheck(
    ticket: dict[str, Any],
    original_text: str,
    revised_text: str,
    revision_diff: dict[str, Any],
) -> dict[str, Any]:
    """Deterministic local recheck when no external `recheck_fn` is injected.

    Never auto-passes verbal-only responses or revisions that leave the flagged
    verbatim quote completely untouched.
    """
    if not revision_diff.get('has_text_change'):
        return {
            'passed': False,
            'evidence_verified': False,
            'verbal_only': True,
            'verifier': 'deterministic_revision_recheck_v2',
            'checked_at': _utc_now(),
            'reason': 'verbal_only_no_text_revision',
            'summary': '未检测到实质性正文修订（仅提供文字说明），根据科研可信度门禁，工单不可自动关闭。',
        }

    quote = str(ticket.get('verbatim_quote') or '').strip()
    if quote and quote in original_text and quote in revised_text:
        return {
            'passed': False,
            'evidence_verified': False,
            'verbal_only': False,
            'verifier': 'deterministic_revision_recheck_v2',
            'checked_at': _utc_now(),
            'reason': 'flagged_verbatim_quote_unchanged',
            'summary': '触发工单的原文片段在修订稿中仍原样保留，未完成针对性修改。',
        }

    return {
        'passed': True,
        'evidence_verified': True,
        'verbal_only': False,
        'verifier': 'deterministic_revision_recheck_v2',
        'checked_at': _utc_now(),
        'reason': 'revision_diff_verified',
        'original_sha256': revision_diff['original_sha256'],
        'revised_sha256': revision_diff['revised_sha256'],
        'change_ratio': revision_diff['change_ratio'],
        'summary': '确定性修订比对通过：检测到实质文本变更且原触发片段已修订，等待/完成作者确认。',
    }


def _ticket_has_expert_dispute(ticket: dict[str, Any]) -> bool:
    opinions = ticket.get('expert_opinions')
    if not isinstance(opinions, list) or not opinions:
        return False
    stances: set[str] = set()
    for op in opinions:
        if not isinstance(op, dict):
            continue
        if op.get('has_dispute') or op.get('dispute') or op.get('conflicting') or op.get('dissent'):
            return True
        raw_stance = str(
            op.get('stance') or op.get('verdict') or op.get('position') or op.get('decision') or ''
        ).strip().lower()
        if raw_stance in ('support', 'agree', 'confirm', 'confirmed', 'flag', 'defect', 'issue', 'keep'):
            stances.add('affirm')
        elif raw_stance in (
            'counter', 'oppose', 'disagree', 'refute', 'challenge', 'dismiss',
            'downgrade', 'abstain', 'false_positive', 'not_a_defect',
        ):
            stances.add('counter')
        elif raw_stance in ('dispute', 'conflict', 'split', 'unresolved'):
            return True
    if 'affirm' in stances and 'counter' in stances:
        return True
    if len(opinions) >= 2 and bool(ticket.get('counter_evidence')):
        return True
    return False


def _compute_dedupe_fingerprint(
    *,
    section: str,
    paragraph_id: str,
    triggered_rules: list[str],
    verbatim_quote: str,
    title: str,
) -> str:
    norm_sec = str(section or '').strip().lower()
    norm_pid = str(paragraph_id or '').strip().lower()
    norm_rules = sorted(r.strip().lower() for r in triggered_rules if str(r).strip())
    norm_quote = re.sub(r'\s+', ' ', str(verbatim_quote or '')).strip().lower()[:160]
    norm_title = re.sub(r'\s+', ' ', str(title or '')).strip().lower()[:120]
    basis = {
        'section': norm_sec,
        'paragraph_id': norm_pid,
        'rules': norm_rules,
        'quote_or_title': norm_quote or norm_title,
    }
    return _sha256_json(basis)[:32]


# ---------------------------------------------------------------------------
# Ticket Workflow Store V2 (SQLite WAL + Immutable SHA-256 Audit Chain)
# ---------------------------------------------------------------------------

_TICKET_STORE_INSTANCES: dict[tuple[str, str], 'TicketWorkflowStoreV2'] = {}
_TICKET_STORE_INSTANCES_LOCK = threading.Lock()


class TicketWorkflowStoreV2:
    """Persistent SQLite WAL store implementing the 11-state V8 Ticket Lifecycle Engine."""

    def __new__(cls, db_path: Path | str | None = None) -> 'TicketWorkflowStoreV2':
        path_key = str(Path(db_path or DEFAULT_V8_DB_PATH).resolve())
        key = (cls.__name__, path_key)
        with _TICKET_STORE_INSTANCES_LOCK:
            inst = _TICKET_STORE_INSTANCES.get(key)
            if inst is None:
                inst = super().__new__(cls)
                inst._init_lock = threading.RLock()
                _TICKET_STORE_INSTANCES[key] = inst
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
                CREATE TABLE IF NOT EXISTS tickets_v2 (
                    ticket_id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    manuscript_key TEXT NOT NULL DEFAULT '',
                    dedupe_fingerprint TEXT NOT NULL DEFAULT '',
                    title TEXT NOT NULL,
                    risk_level TEXT NOT NULL,
                    status TEXT NOT NULL,
                    section TEXT NOT NULL DEFAULT '',
                    paragraph_id TEXT NOT NULL DEFAULT '',
                    verbatim_quote TEXT NOT NULL DEFAULT '',
                    triggered_rules_json TEXT NOT NULL DEFAULT '[]',
                    supporting_evidence_json TEXT NOT NULL DEFAULT '[]',
                    counter_evidence_json TEXT NOT NULL DEFAULT '[]',
                    expert_opinions_json TEXT NOT NULL DEFAULT '[]',
                    uncertainty TEXT NOT NULL DEFAULT '',
                    revision_suggestion TEXT NOT NULL DEFAULT '',
                    author_revision_text TEXT NOT NULL DEFAULT '',
                    author_response TEXT NOT NULL DEFAULT '',
                    recheck_result_json TEXT NOT NULL DEFAULT 'null',
                    evidence_verification_required INTEGER NOT NULL DEFAULT 1,
                    requires_author_confirmation INTEGER NOT NULL DEFAULT 1,
                    dependencies_json TEXT NOT NULL DEFAULT '[]',
                    cluster_id TEXT NOT NULL DEFAULT '',
                    revision_diff_json TEXT NOT NULL DEFAULT 'null',
                    version_history_json TEXT NOT NULL DEFAULT '[]',
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_tickets_v2_project_status
                    ON tickets_v2(project_id, status);
                CREATE INDEX IF NOT EXISTS idx_tickets_v2_project_risk
                    ON tickets_v2(project_id, risk_level, updated_at DESC);
                CREATE INDEX IF NOT EXISTS idx_tickets_v2_project_fp
                    ON tickets_v2(project_id, manuscript_key, dedupe_fingerprint);

                CREATE TABLE IF NOT EXISTS ticket_audit_log (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT,
                    audit_id TEXT NOT NULL UNIQUE,
                    ticket_id TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    action TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    from_status TEXT NOT NULL,
                    to_status TEXT NOT NULL,
                    note TEXT NOT NULL DEFAULT '',
                    payload_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    prev_hash TEXT NOT NULL,
                    entry_hash TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_ticket_audit_project_seq
                    ON ticket_audit_log(project_id, seq ASC);
                CREATE INDEX IF NOT EXISTS idx_ticket_audit_ticket_seq
                    ON ticket_audit_log(ticket_id, seq ASC);

                CREATE TRIGGER IF NOT EXISTS trg_ticket_audit_log_no_update
                BEFORE UPDATE ON ticket_audit_log
                BEGIN
                    SELECT RAISE(ABORT, 'ticket_audit_log is append-only and immutable');
                END;

                CREATE TRIGGER IF NOT EXISTS trg_ticket_audit_log_no_delete
                BEFORE DELETE ON ticket_audit_log
                BEGIN
                    SELECT RAISE(ABORT, 'ticket_audit_log is append-only and immutable');
                END;
                """
            )

    @staticmethod
    def _hydrate_ticket(row: sqlite3.Row) -> dict[str, Any]:
        return {
            'schema': SCHEMA_TICKET_V2,
            'ticket_id': row['ticket_id'],
            'project_id': row['project_id'],
            'manuscript_key': row['manuscript_key'],
            'title': row['title'],
            'risk_level': row['risk_level'],
            'status': row['status'],
            'status_label': STATE_LABELS_ZH.get(row['status'], row['status']),
            'section': row['section'],
            'paragraph_id': row['paragraph_id'],
            'verbatim_quote': row['verbatim_quote'],
            'triggered_rules': _safe_json_loads(row['triggered_rules_json'], []),
            'supporting_evidence': _safe_json_loads(row['supporting_evidence_json'], []),
            'counter_evidence': _safe_json_loads(row['counter_evidence_json'], []),
            'expert_opinions': _safe_json_loads(row['expert_opinions_json'], []),
            'uncertainty': row['uncertainty'],
            'revision_suggestion': row['revision_suggestion'],
            'author_revision_text': row['author_revision_text'],
            'author_response': row['author_response'],
            'recheck_result': _safe_json_loads(row['recheck_result_json'], None),
            'evidence_verification_required': bool(row['evidence_verification_required']),
            'requires_author_confirmation': bool(row['requires_author_confirmation']),
            'dependencies': _safe_json_loads(row['dependencies_json'], []),
            'cluster_id': row['cluster_id'],
            'revision_diff': _safe_json_loads(row['revision_diff_json'], None),
            'version_history': _safe_json_loads(row['version_history_json'], []),
            'metadata': _safe_json_loads(row['metadata_json'], {}),
            'allowed_next_states': list(ALLOWED_TRANSITIONS_V2.get(row['status'], ())),
            'created_at': row['created_at'],
            'updated_at': row['updated_at'],
        }

    def _append_audit_locked(
        self,
        conn: sqlite3.Connection,
        *,
        ticket_id: str,
        project_id: str,
        action: str,
        actor: str,
        from_status: str,
        to_status: str,
        note: str = '',
        payload: dict[str, Any] | None = None,
        created_at: str | None = None,
    ) -> dict[str, Any]:
        ts = created_at or _utc_now()
        audit_id = 'aud_' + uuid4().hex[:16]
        prev_row = conn.execute(
            'SELECT entry_hash FROM ticket_audit_log WHERE project_id = ? ORDER BY seq DESC LIMIT 1',
            (project_id,),
        ).fetchone()
        prev_hash = str(prev_row['entry_hash']) if prev_row else ('0' * 64)
        clean_payload = dict(payload or {})
        payload_str = _canonical_json(clean_payload)
        hash_input = {
            'audit_id': audit_id,
            'ticket_id': ticket_id,
            'project_id': project_id,
            'action': action,
            'actor': actor,
            'from_status': from_status,
            'to_status': to_status,
            'note': str(note or ''),
            'payload_json': payload_str,
            'created_at': ts,
            'prev_hash': prev_hash,
        }
        entry_hash = _sha256_json(hash_input)
        cur = conn.execute(
            """
            INSERT INTO ticket_audit_log (
                audit_id, ticket_id, project_id, action, actor,
                from_status, to_status, note, payload_json,
                created_at, prev_hash, entry_hash
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                audit_id,
                ticket_id,
                project_id,
                action,
                actor,
                from_status,
                to_status,
                str(note or ''),
                payload_str,
                ts,
                prev_hash,
                entry_hash,
            ),
        )
        return {
            'seq': int(cur.lastrowid),
            'audit_id': audit_id,
            'ticket_id': ticket_id,
            'project_id': project_id,
            'action': action,
            'actor': actor,
            'from_status': from_status,
            'to_status': to_status,
            'note': str(note or ''),
            'payload': clean_payload,
            'created_at': ts,
            'prev_hash': prev_hash,
            'entry_hash': entry_hash,
        }

    # -----------------------------------------------------------------------
    # CRUD & Creation
    # -----------------------------------------------------------------------

    def create_ticket(
        self,
        *,
        project_id: str,
        title: str,
        manuscript_key: str = '',
        risk_level: str = 'medium',
        status: str = 'Detected',
        section: str = '',
        paragraph_id: str = '',
        verbatim_quote: str = '',
        triggered_rules: list[str] | str | None = None,
        supporting_evidence: list[Any] | None = None,
        counter_evidence: list[Any] | None = None,
        expert_opinions: list[Any] | None = None,
        uncertainty: str = '',
        revision_suggestion: str = '',
        evidence_verification_required: bool = True,
        requires_author_confirmation: bool = True,
        dependencies: list[str] | None = None,
        cluster_id: str = '',
        actor: str = 'system',
        metadata: dict[str, Any] | None = None,
        ticket_id: str | None = None,
    ) -> dict[str, Any]:
        clean_pid = _require_project_id(project_id)
        clean_title = str(title or '').strip()
        if not clean_title:
            raise ValueError('工单标题 title 不能为空。')
        clean_risk = _normalize_risk_level(risk_level)
        clean_actor = _normalize_actor(actor)
        clean_status = str(status or 'Detected').strip()
        if clean_status not in TICKET_STATES_V2:
            raise InvalidTransitionError(
                f'非法工单初始状态 {clean_status!r}，必须属于 11 态有限状态机。',
                from_status='',
                to_status=clean_status,
                allowed=tuple(sorted(INITIAL_CREATE_STATES)),
            )
        if clean_status in FINALIZING_STATES:
            if clean_actor in NON_CLOSING_ACTORS:
                raise EpistemicPermissionError(
                    f'硬性门禁拦截：{clean_actor} 绝不可直接创建已关闭/终态工单 ({clean_status})。',
                    actor=clean_actor,
                    target_status=clean_status,
                    code='model_cannot_close_ticket',
                )
            raise InvalidTransitionError(
                f'工单不可直接创建为终态 {clean_status!r}，必须经过完整审查与复核流程。',
                from_status='',
                to_status=clean_status,
                allowed=tuple(sorted(INITIAL_CREATE_STATES)),
            )
        if clean_status not in INITIAL_CREATE_STATES:
            raise InvalidTransitionError(
                f'工单初始状态不可为 {clean_status!r}，仅允许从 {sorted(INITIAL_CREATE_STATES)} 启动。',
                from_status='',
                to_status=clean_status,
                allowed=tuple(sorted(INITIAL_CREATE_STATES)),
            )

        tid = str(ticket_id or '').strip() or ('tkt_' + uuid4().hex[:12])
        clean_ms = str(manuscript_key or '').strip()
        clean_sec = str(section or '').strip()
        clean_para = str(paragraph_id or '').strip()
        clean_quote = str(verbatim_quote or '').strip()
        clean_rules = _normalize_str_list(triggered_rules)
        clean_supp = _normalize_item_list(supporting_evidence)
        clean_counter = _normalize_item_list(counter_evidence)
        clean_opinions = _normalize_item_list(expert_opinions)
        clean_deps = _normalize_str_list(dependencies)
        clean_cluster = str(cluster_id or '').strip()
        clean_meta = dict(metadata or {})
        fp = _compute_dedupe_fingerprint(
            section=clean_sec,
            paragraph_id=clean_para,
            triggered_rules=clean_rules,
            verbatim_quote=clean_quote,
            title=clean_title,
        )
        now = _utc_now()
        history = [{
            'version': 1,
            'action': 'create',
            'actor': clean_actor,
            'from_status': '',
            'to_status': clean_status,
            'note': '工单创建',
            'timestamp': now,
        }]

        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO tickets_v2 (
                    ticket_id, project_id, manuscript_key, dedupe_fingerprint,
                    title, risk_level, status, section, paragraph_id, verbatim_quote,
                    triggered_rules_json, supporting_evidence_json, counter_evidence_json,
                    expert_opinions_json, uncertainty, revision_suggestion,
                    author_revision_text, author_response, recheck_result_json,
                    evidence_verification_required, requires_author_confirmation,
                    dependencies_json, cluster_id, revision_diff_json,
                    version_history_json, metadata_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    tid,
                    clean_pid,
                    clean_ms,
                    fp,
                    clean_title,
                    clean_risk,
                    clean_status,
                    clean_sec,
                    clean_para,
                    clean_quote,
                    json.dumps(clean_rules, ensure_ascii=False),
                    json.dumps(clean_supp, ensure_ascii=False),
                    json.dumps(clean_counter, ensure_ascii=False),
                    json.dumps(clean_opinions, ensure_ascii=False),
                    str(uncertainty or '').strip(),
                    str(revision_suggestion or '').strip(),
                    '',
                    '',
                    'null',
                    1 if evidence_verification_required else 0,
                    1 if requires_author_confirmation else 0,
                    json.dumps(clean_deps, ensure_ascii=False),
                    clean_cluster,
                    'null',
                    json.dumps(history, ensure_ascii=False),
                    json.dumps(clean_meta, ensure_ascii=False),
                    now,
                    now,
                ),
            )
            self._append_audit_locked(
                conn,
                ticket_id=tid,
                project_id=clean_pid,
                action='create',
                actor=clean_actor,
                from_status='',
                to_status=clean_status,
                note=clean_title,
                payload={
                    'risk_level': clean_risk,
                    'section': clean_sec,
                    'paragraph_id': clean_para,
                    'triggered_rules': clean_rules,
                    'evidence_verification_required': bool(evidence_verification_required),
                    'requires_author_confirmation': bool(requires_author_confirmation),
                },
                created_at=now,
            )
            row = conn.execute('SELECT * FROM tickets_v2 WHERE ticket_id = ?', (tid,)).fetchone()
        assert row is not None
        return self._hydrate_ticket(row)

    def get_ticket(self, ticket_id: str, *, project_id: str | None = None) -> dict[str, Any] | None:
        tid = str(ticket_id or '').strip()
        if not tid:
            return None
        with self._lock, self._connect() as conn:
            if project_id is not None:
                clean_pid = _require_project_id(project_id)
                row = conn.execute(
                    'SELECT * FROM tickets_v2 WHERE ticket_id = ? AND project_id = ?',
                    (tid, clean_pid),
                ).fetchone()
            else:
                row = conn.execute(
                    'SELECT * FROM tickets_v2 WHERE ticket_id = ?',
                    (tid,),
                ).fetchone()
        return self._hydrate_ticket(row) if row is not None else None

    # -----------------------------------------------------------------------
    # Strict 11-State Transition Engine
    # -----------------------------------------------------------------------

    def transition_ticket(
        self,
        ticket_id: str,
        to_status: str,
        *,
        actor: str,
        note: str = '',
        evidence: Any = None,
        rejection_evidence: Any = None,
        recheck_receipt: dict[str, Any] | None = None,
        author_confirmed: bool = False,
        project_id: str | None = None,
    ) -> dict[str, Any]:
        tid = str(ticket_id or '').strip()
        if not tid:
            raise ValueError('ticket_id 不能为空。')
        target = str(to_status or '').strip()
        if target not in TICKET_STATES_V2:
            raise InvalidTransitionError(
                f'未知工单目标状态 {target!r}，有效状态集为 {TICKET_STATES_V2}。',
                from_status='',
                to_status=target,
                allowed=TICKET_STATES_V2,
            )
        clean_actor = _normalize_actor(actor)

        # HARD CREDIBILITY GATE #1: Model / Agent / System NEVER closes a ticket!
        if clean_actor in NON_CLOSING_ACTORS and target in FINALIZING_STATES:
            raise EpistemicPermissionError(
                f'硬性科研可信度门禁：{clean_actor} 严禁将工单流转至终态 {target!r}，'
                f'仅作者本人（author）在满足证据核验条件后可关闭、驳回或暂缓工单。',
                actor=clean_actor,
                target_status=target,
                code='model_cannot_close_ticket',
            )

        with self._lock, self._connect() as conn:
            if project_id is not None:
                clean_pid = _require_project_id(project_id)
                row = conn.execute(
                    'SELECT * FROM tickets_v2 WHERE ticket_id = ? AND project_id = ?',
                    (tid, clean_pid),
                ).fetchone()
            else:
                row = conn.execute(
                    'SELECT * FROM tickets_v2 WHERE ticket_id = ?',
                    (tid,),
                ).fetchone()
            if row is None:
                raise KeyError(f'未找到工单 {tid!r}。')

            ticket = self._hydrate_ticket(row)
            current = ticket['status']
            allowed = ALLOWED_TRANSITIONS_V2.get(current, ())

            # Strict 11-state transition matrix enforcement
            if target not in allowed:
                raise InvalidTransitionError(
                    f'非法状态跳转：{current!r} -> {target!r}（当前状态仅允许流转至 {list(allowed)}）。',
                    from_status=current,
                    to_status=target,
                    allowed=allowed,
                )

            # HARD CREDIBILITY GATE #2: Resolved requires real recheck_receipt + author_confirmed
            if target == 'Resolved':
                if ticket['requires_author_confirmation'] and clean_actor != 'author':
                    raise EpistemicPermissionError(
                        f'需要作者确认的工单仅允许 actor="author" 关闭，已拒绝 actor={clean_actor!r}。',
                        actor=clean_actor,
                        target_status=target,
                        code='author_required_for_resolution',
                    )
                missing: list[str] = []
                if ticket['requires_author_confirmation'] and author_confirmed is not True:
                    missing.append('author_confirmed=True')
                if ticket['evidence_verification_required']:
                    if not isinstance(recheck_receipt, dict):
                        missing.append('recheck_receipt')
                    else:
                        if recheck_receipt.get('passed') is not True:
                            missing.append('recheck_receipt.passed=True')
                        if recheck_receipt.get('evidence_verified') is not True:
                            missing.append('recheck_receipt.evidence_verified=True')
                        if recheck_receipt.get('verbal_only') is True:
                            missing.append('non_verbal_verified_evidence')
                if missing:
                    raise EvidenceRequiredError(
                        '硬性证据门禁拦截：需要证据核验的工单严禁仅凭口头说明或未经验证的修订关闭，'
                        f'缺少必要条件：{", ".join(missing)}。',
                        ticket_id=tid,
                        missing_requirements=missing,
                    )

            # HARD CREDIBILITY GATE #3: Rejected with Evidence requires author + non-empty evidence
            effective_rejection_ev = rejection_evidence if rejection_evidence is not None else evidence
            if target == 'Rejected with Evidence':
                if clean_actor != 'author':
                    raise EpistemicPermissionError(
                        f'附证据驳回（Rejected with Evidence）仅允许 actor="author" 执行，已拒绝 actor={clean_actor!r}。',
                        actor=clean_actor,
                        target_status=target,
                        code='author_required_for_rejection',
                    )
                if not _has_substantive_evidence(effective_rejection_ev):
                    raise EvidenceRequiredError(
                        '硬性门禁拦截：流转至 Rejected with Evidence 必须提供非空的实质反证/驳回证据（rejection_evidence）。',
                        ticket_id=tid,
                        missing_requirements=['rejection_evidence'],
                    )

            # Deferred also requires human author confirmation
            if target == 'Deferred' and clean_actor != 'author':
                raise EpistemicPermissionError(
                    f'暂缓工单（Deferred）仅允许 actor="author" 执行，已拒绝 actor={clean_actor!r}。',
                    actor=clean_actor,
                    target_status=target,
                    code='author_required_for_deferral',
                )

            # Update ticket fields cleanly
            now = _utc_now()
            supp_ev = list(ticket['supporting_evidence'])
            counter_ev = list(ticket['counter_evidence'])
            author_response = ticket['author_response']
            new_recheck = ticket['recheck_result']

            if target == 'Rejected with Evidence' and effective_rejection_ev is not None:
                if isinstance(effective_rejection_ev, list):
                    counter_ev.extend(effective_rejection_ev)
                else:
                    counter_ev.append(effective_rejection_ev)
            elif evidence is not None and _has_substantive_evidence(evidence):
                if target == 'Counter Review':
                    if isinstance(evidence, list):
                        counter_ev.extend(evidence)
                    else:
                        counter_ev.append(evidence)
                else:
                    if isinstance(evidence, list):
                        supp_ev.extend(evidence)
                    else:
                        supp_ev.append(evidence)

            if clean_actor == 'author' and str(note or '').strip():
                author_response = str(note).strip()

            if isinstance(recheck_receipt, dict):
                new_recheck = dict(recheck_receipt)

            history = list(ticket['version_history'])
            history.append({
                'version': len(history) + 1,
                'action': 'transition',
                'actor': clean_actor,
                'from_status': current,
                'to_status': target,
                'note': str(note or '').strip(),
                'author_confirmed': bool(author_confirmed),
                'has_recheck_receipt': isinstance(recheck_receipt, dict),
                'timestamp': now,
            })

            conn.execute(
                """
                UPDATE tickets_v2 SET
                    status = ?,
                    supporting_evidence_json = ?,
                    counter_evidence_json = ?,
                    author_response = ?,
                    recheck_result_json = ?,
                    version_history_json = ?,
                    updated_at = ?
                WHERE ticket_id = ?
                """,
                (
                    target,
                    json.dumps(supp_ev, ensure_ascii=False),
                    json.dumps(counter_ev, ensure_ascii=False),
                    author_response,
                    json.dumps(new_recheck, ensure_ascii=False),
                    json.dumps(history, ensure_ascii=False),
                    now,
                    tid,
                ),
            )
            self._append_audit_locked(
                conn,
                ticket_id=tid,
                project_id=ticket['project_id'],
                action='transition',
                actor=clean_actor,
                from_status=current,
                to_status=target,
                note=str(note or '').strip(),
                payload={
                    'author_confirmed': bool(author_confirmed),
                    'evidence_provided': _has_substantive_evidence(effective_rejection_ev if target == 'Rejected with Evidence' else evidence),
                    'recheck_passed': bool(recheck_receipt.get('passed') is True) if isinstance(recheck_receipt, dict) else None,
                    'recheck_evidence_verified': bool(recheck_receipt.get('evidence_verified') is True) if isinstance(recheck_receipt, dict) else None,
                },
                created_at=now,
            )
            updated_row = conn.execute('SELECT * FROM tickets_v2 WHERE ticket_id = ?', (tid,)).fetchone()
        assert updated_row is not None
        return self._hydrate_ticket(updated_row)

    # -----------------------------------------------------------------------
    # Safe Reversible Undo (Appends Compensating Audit Entry)
    # -----------------------------------------------------------------------

    def undo_last_transition(
        self,
        ticket_id: str,
        *,
        actor: str = 'author',
        note: str = '',
        project_id: str | None = None,
    ) -> dict[str, Any]:
        """Safely undo the most recent reversible transition by appending a compensating entry.

        NEVER deletes or modifies any existing row in `ticket_audit_log`.
        Refuses finalized `Resolved` tickets (caller must reopen via `transition_ticket(..., 'Rechecking')`).
        """
        tid = str(ticket_id or '').strip()
        if not tid:
            raise ValueError('ticket_id 不能为空。')
        clean_actor = _normalize_actor(actor)
        if clean_actor in NON_CLOSING_ACTORS:
            raise EpistemicPermissionError(
                f'{clean_actor} 无权撤销工单流转，仅人类作者/审阅者可执行安全撤销。',
                actor=clean_actor,
                target_status='',
                code='model_cannot_undo_ticket',
            )

        with self._lock, self._connect() as conn:
            if project_id is not None:
                clean_pid = _require_project_id(project_id)
                row = conn.execute(
                    'SELECT * FROM tickets_v2 WHERE ticket_id = ? AND project_id = ?',
                    (tid, clean_pid),
                ).fetchone()
            else:
                row = conn.execute('SELECT * FROM tickets_v2 WHERE ticket_id = ?', (tid,)).fetchone()
            if row is None:
                raise KeyError(f'未找到工单 {tid!r}。')

            ticket = self._hydrate_ticket(row)
            current = ticket['status']
            if current == 'Resolved':
                raise UnsafeUndoError(
                    '已解决（Resolved）的终态工单禁止直接撤销；若发现回归或新证据，'
                    '请通过标准流转 `transition_ticket(..., "Rechecking")` 显式重启复核。'
                )

            last_tx = conn.execute(
                """
                SELECT seq, audit_id, action, from_status, to_status
                FROM ticket_audit_log
                WHERE ticket_id = ? AND action IN ('transition', 'undo_transition')
                ORDER BY seq DESC
                LIMIT 1
                """,
                (tid,),
            ).fetchone()
            if last_tx is None or last_tx['action'] != 'transition':
                raise UnsafeUndoError('当前工单没有可安全撤销的最近状态流转记录。')

            prev_from = str(last_tx['from_status'])
            prev_to = str(last_tx['to_status'])
            if prev_to != current:
                raise UnsafeUndoError(
                    f'当前状态 {current!r} 与最近流转目标状态 {prev_to!r} 不一致，拒绝撤销。'
                )
            if (prev_from, prev_to) not in SAFE_REVERSIBLE_TRANSITIONS_V2:
                raise UnsafeUndoError(
                    f'流转 {prev_from!r} -> {prev_to!r} 不属于安全可逆操作，拒绝直接撤销。'
                )
            if prev_from not in ALLOWED_TRANSITIONS_V2.get(current, ()):
                raise UnsafeUndoError(
                    f'回退路径 {current!r} -> {prev_from!r} 不在合法状态机转换表中。'
                )

            now = _utc_now()
            undo_note = str(note or '').strip() or f'安全撤销上一步流转（补偿审计 #{last_tx["seq"]}: {prev_from} -> {prev_to}）'
            history = list(ticket['version_history'])
            history.append({
                'version': len(history) + 1,
                'action': 'undo_transition',
                'actor': clean_actor,
                'from_status': current,
                'to_status': prev_from,
                'compensated_audit_seq': int(last_tx['seq']),
                'compensated_audit_id': str(last_tx['audit_id']),
                'note': undo_note,
                'timestamp': now,
            })

            conn.execute(
                """
                UPDATE tickets_v2 SET
                    status = ?,
                    version_history_json = ?,
                    updated_at = ?
                WHERE ticket_id = ?
                """,
                (
                    prev_from,
                    json.dumps(history, ensure_ascii=False),
                    now,
                    tid,
                ),
            )
            self._append_audit_locked(
                conn,
                ticket_id=tid,
                project_id=ticket['project_id'],
                action='undo_transition',
                actor=clean_actor,
                from_status=current,
                to_status=prev_from,
                note=undo_note,
                payload={
                    'compensated_audit_seq': int(last_tx['seq']),
                    'compensated_audit_id': str(last_tx['audit_id']),
                    'reverted_transition': [prev_from, prev_to],
                },
                created_at=now,
            )
            updated_row = conn.execute('SELECT * FROM tickets_v2 WHERE ticket_id = ?', (tid,)).fetchone()
        assert updated_row is not None
        return self._hydrate_ticket(updated_row)

    # -----------------------------------------------------------------------
    # Revision Submission & Deterministic Recheck Loop
    # -----------------------------------------------------------------------

    def submit_revision_and_recheck(
        self,
        ticket_id: str,
        *,
        revised_text: str,
        original_text: str,
        author_response: str = '',
        recheck_fn: Callable[[dict[str, Any], str, str, dict[str, Any]], dict[str, Any]] | None = None,
        actor: str = 'author',
        author_confirmed: bool = True,
        project_id: str | None = None,
    ) -> dict[str, Any]:
        """Execute full author revision -> diff -> recheck -> Resolved|Unresolved loop.

        Strictly enforces:
          - Only `actor == 'author'` may submit an author revision & confirm closure.
          - Transitions strictly through `Awaiting Author|Unresolved -> Revision Submitted -> Rechecking -> Resolved|Unresolved`.
          - Verbal-only explanation without substantive verified revision NEVER closes
            an `evidence_verification_required=True` ticket (lands in `Unresolved`).
        """
        clean_actor = _normalize_actor(actor)
        if clean_actor in NON_CLOSING_ACTORS or clean_actor != 'author':
            raise EpistemicPermissionError(
                f'提交稿件修订与确认复核仅允许 actor="author" 执行，已拒绝 actor={clean_actor!r}。',
                actor=clean_actor,
                target_status='Revision Submitted',
                code='author_required_for_revision',
            )

        ticket = self.get_ticket(ticket_id, project_id=project_id)
        if ticket is None:
            raise KeyError(f'未找到工单 {ticket_id!r}。')
        if ticket['status'] not in ('Awaiting Author', 'Unresolved'):
            raise InvalidTransitionError(
                f'工单当前处于 {ticket["status"]!r} 状态，仅 Awaiting Author 或 Unresolved 状态可提交修订。',
                from_status=ticket['status'],
                to_status='Revision Submitted',
                allowed=ALLOWED_TRANSITIONS_V2.get(ticket['status'], ()),
            )

        rev_diff = _compute_revision_diff(original_text, revised_text)
        transitions_applied: list[str] = []

        # Persist author revision text, diff, and author response before state hops
        now = _utc_now()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                UPDATE tickets_v2 SET
                    author_revision_text = ?,
                    author_response = ?,
                    revision_diff_json = ?,
                    updated_at = ?
                WHERE ticket_id = ?
                """,
                (
                    str(revised_text or ''),
                    str(author_response or '').strip(),
                    json.dumps(rev_diff, ensure_ascii=False),
                    now,
                    ticket['ticket_id'],
                ),
            )

        # Hop 1: Awaiting Author|Unresolved -> Revision Submitted
        self.transition_ticket(
            ticket['ticket_id'],
            'Revision Submitted',
            actor='author',
            note=str(author_response or '').strip() or '作者已提交修订文本',
            evidence={'revision_diff_summary': {
                'has_text_change': rev_diff['has_text_change'],
                'change_ratio': rev_diff['change_ratio'],
                'revised_sha256': rev_diff['revised_sha256'],
            }},
            project_id=ticket['project_id'],
        )
        transitions_applied.append('Revision Submitted')

        # Hop 2: Revision Submitted -> Rechecking (system initiates deterministic recheck)
        rechecking_ticket = self.transition_ticket(
            ticket['ticket_id'],
            'Rechecking',
            actor='system',
            note='启动修订定向确定性复核',
            project_id=ticket['project_id'],
        )
        transitions_applied.append('Rechecking')

        # Run real deterministic recheck
        if recheck_fn is not None:
            raw_receipt = recheck_fn(rechecking_ticket, original_text, revised_text, rev_diff)
            if not isinstance(raw_receipt, dict):
                raise ValueError('recheck_fn 必须返回 dict 类型的复核回执。')
            receipt = dict(raw_receipt)
            receipt.setdefault('checked_at', _utc_now())
            receipt.setdefault('verifier', 'custom_recheck_fn')
        else:
            receipt = _default_deterministic_recheck(rechecking_ticket, original_text, revised_text, rev_diff)

        # Enforce verbal-only guard even if a custom recheck_fn forgot to flag it when no diff & evidence_verified not explicitly True
        verbal_only_blocked = (
            rechecking_ticket['evidence_verification_required']
            and (
                receipt.get('verbal_only') is True
                or receipt.get('passed') is not True
                or receipt.get('evidence_verified') is not True
            )
        )

        # Hop 3: Rechecking -> Resolved (only if verified & author_confirmed) OR Unresolved
        if not verbal_only_blocked and receipt.get('passed') is True and (
            not rechecking_ticket['evidence_verification_required']
            or receipt.get('evidence_verified') is True
        ):
            if author_confirmed is True:
                final_ticket = self.transition_ticket(
                    ticket['ticket_id'],
                    'Resolved',
                    actor='author',
                    note=str(author_response or '').strip() or '复核通过并经作者确认关闭',
                    recheck_receipt=receipt,
                    author_confirmed=True,
                    project_id=ticket['project_id'],
                )
                transitions_applied.append('Resolved')
            else:
                # Recheck passed, but author hasn't given final confirmation yet -> stay in Rechecking
                with self._lock, self._connect() as conn:
                    conn.execute(
                        'UPDATE tickets_v2 SET recheck_result_json = ?, updated_at = ? WHERE ticket_id = ?',
                        (json.dumps(receipt, ensure_ascii=False), _utc_now(), ticket['ticket_id']),
                    )
                final_ticket = self.get_ticket(ticket['ticket_id'], project_id=ticket['project_id'])
                assert final_ticket is not None
        else:
            reason_msg = str(
                receipt.get('summary')
                or receipt.get('reason')
                or '复核未通过或缺少已验证的实质修订证据，保持未解决状态。'
            )
            final_ticket = self.transition_ticket(
                ticket['ticket_id'],
                'Unresolved',
                actor='system',
                note=reason_msg,
                recheck_receipt=receipt,
                project_id=ticket['project_id'],
            )
            transitions_applied.append('Unresolved')

        return {
            'schema': SCHEMA_TICKET_V2,
            'ticket': final_ticket,
            'revision_diff': rev_diff,
            'recheck_result': receipt,
            'transitions_applied': transitions_applied,
            'closed': final_ticket['status'] == 'Resolved',
            'awaiting_final_author_confirmation': (
                final_ticket['status'] == 'Rechecking' and author_confirmed is not True
            ),
        }

    # -----------------------------------------------------------------------
    # Auto-Generation from Quality & Expert Results (Dedup + Dependency Wiring)
    # -----------------------------------------------------------------------

    def create_tickets_from_quality_and_experts(
        self,
        project_id: str,
        manuscript_key: str,
        quality_result: dict[str, Any] | None,
        expert_result: dict[str, Any] | None = None,
        *,
        initial_status: str = 'Awaiting Author',
    ) -> dict[str, Any]:
        """Convert quality engine findings & expert panel outputs into deduplicated,
        dependency-wired Ticket V2 records inside `project_id`.
        """
        clean_pid = _require_project_id(project_id)
        clean_ms = str(manuscript_key or '').strip()
        if initial_status not in INITIAL_CREATE_STATES:
            raise InvalidTransitionError(
                f'批量建单初始状态仅允许 {sorted(INITIAL_CREATE_STATES)}，收到 {initial_status!r}。',
                from_status='',
                to_status=initial_status,
                allowed=tuple(sorted(INITIAL_CREATE_STATES)),
            )

        raw_candidates: list[dict[str, Any]] = []

        # 1. Extract findings from quality_result (supports V8 Quality V2, V8 10-dim, V7 deep_quality, Track A)
        if isinstance(quality_result, dict):
            for key in ('findings', 'issues', 'rule_hits', 'claim_risks', 'statistical_checks', 'reproducibility_gaps'):
                items = quality_result.get(key)
                if isinstance(items, list):
                    for it in items:
                        if isinstance(it, dict):
                            raw_candidates.append(self._normalize_quality_candidate(it, default_source=key))
            # Native V8 Scientific Quality V2 rule_evaluations
            for ev in (quality_result.get('rule_evaluations') or []):
                if isinstance(ev, dict) and ev.get('status') in ('risk_detected', 'not_reported', 'partial'):
                    locs = ev.get('evidence_locators') or []
                    quotes = ev.get('verbatim_quotes') or []
                    q0 = quotes[0].get('quote', '') if quotes and isinstance(quotes[0], dict) else ''
                    raw_candidates.append(self._normalize_quality_candidate({
                        'rule_id': ev.get('rule_id', ''),
                        'title': ev.get('title_zh') or ev.get('rule_id', '学科规则质量问题'),
                        'risk_level': ev.get('risk_level', 'medium'),
                        'section': ev.get('discipline') or 'Methods',
                        'paragraph_id': locs[0] if locs else '',
                        'verbatim_quote': q0,
                        'uncertainty': ev.get('epistemic_class') or ev.get('status', ''),
                        'revision_suggestion': ev.get('remediation_hint', ''),
                    }, default_source='quality_v2_rule'))
            # Native V8 Scientific Quality V2 statistics.detailed_checks
            stats_blk = quality_result.get('statistics')
            if isinstance(stats_blk, dict):
                for chk in (stats_blk.get('detailed_checks') or []):
                    if isinstance(chk, dict) and chk.get('status') in ('conflict', 'needs_review'):
                        raw_candidates.append(self._normalize_quality_candidate({
                            'rule_id': chk.get('check_id', ''),
                            'title': f'统计审查：{chk.get("check_type", "统计疑点")}',
                            'risk_level': chk.get('severity', 'high' if chk.get('status') == 'conflict' else 'medium'),
                            'section': 'Results',
                            'paragraph_id': chk.get('locator', ''),
                            'verbatim_quote': chk.get('detail', ''),
                            'uncertainty': chk.get('epistemic_class', ''),
                            'revision_suggestion': chk.get('action_hint', ''),
                        }, default_source='quality_v2_statistics'))
            # Native V8 Scientific Quality V2 claims.claims
            claims_blk = quality_result.get('claims')
            if isinstance(claims_blk, dict):
                for cl in (claims_blk.get('claims') or []):
                    if isinstance(cl, dict) and cl.get('strength_level') in ('Potentially Overstated', 'Insufficient Evidence', 'Not Verifiable'):
                        raw_candidates.append(self._normalize_quality_candidate({
                            'rule_id': cl.get('claim_id', ''),
                            'title': f'结论边界风险（{cl.get("strength_level")}）',
                            'risk_level': 'high' if cl.get('strength_level') == 'Potentially Overstated' else 'medium',
                            'section': cl.get('section') or 'Discussion',
                            'paragraph_id': cl.get('paragraph_id', ''),
                            'verbatim_quote': cl.get('verbatim_quote', ''),
                            'uncertainty': 'B_context_supported_method_concern',
                            'revision_suggestion': cl.get('cautious_suggestion', ''),
                        }, default_source='quality_v2_claim_strength'))
            dims = quality_result.get('dimensions')
            if isinstance(dims, dict):
                for dim_name, dim_val in dims.items():
                    if isinstance(dim_val, dict):
                        for sub_key in ('findings', 'issues', 'rule_hits'):
                            for it in (dim_val.get(sub_key) or []):
                                if isinstance(it, dict):
                                    raw_candidates.append(
                                        self._normalize_quality_candidate(it, default_source=str(dim_name))
                                    )
            elif isinstance(dims, list):
                for dim_val in dims:
                    if isinstance(dim_val, dict):
                        dname = str(dim_val.get('dimension') or dim_val.get('name') or 'quality')
                        for sub_key in ('findings', 'issues', 'rule_hits'):
                            for it in (dim_val.get(sub_key) or []):
                                if isinstance(it, dict):
                                    raw_candidates.append(
                                        self._normalize_quality_candidate(it, default_source=dname)
                                    )

        # 2. Extract expert opinions / counter-reviews / adjudications from expert_result
        expert_items: list[dict[str, Any]] = []
        if isinstance(expert_result, dict):
            for key in ('expert_opinions', 'opinions', 'adjudications', 'counter_reviews', 'findings', 'conflicts', 'panel_results'):
                items = expert_result.get(key)
                if isinstance(items, list):
                    for it in items:
                        if isinstance(it, dict):
                            expert_items.append({'_bucket': key, **it})
            # Native V8 Dynamic Expert Collaboration V2 expert_outputs
            for out in (expert_result.get('expert_outputs') or []):
                if isinstance(out, dict):
                    locs = out.get('evidence_locations') or []
                    quotes = out.get('direct_quotes') or []
                    q0 = quotes[0].get('quote', '') if quotes and isinstance(quotes[0], dict) else ''
                    p0 = locs[0].get('paragraph_id', '') if locs and isinstance(locs[0], dict) else (str(locs[0]) if locs else '')
                    expert_items.append({
                        '_bucket': 'expert_outputs',
                        'expert_role': out.get('expert_role') or out.get('expert_id', 'expert'),
                        'stance': 'counter' if out.get('expert_id') == 'independent_counter_reviewer' else 'confirm',
                        'title': f"{out.get('expert_role', '专家')}意见：{out.get('recommended_action', '')[:48]}",
                        'summary': '；'.join((out.get('supporting_arguments') or [])[:2]),
                        'paragraph_id': p0,
                        'verbatim_quote': q0,
                        'counter_evidence': [{'summary': c} for c in (out.get('counterarguments') or [])[:3]],
                        'uncertainty': out.get('uncertainty', ''),
                        'revision_suggestion': out.get('recommended_action', ''),
                    })

        # Index existing tickets for this project + manuscript by fingerprint
        existing_by_fp: dict[str, dict[str, Any]] = {}
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                'SELECT * FROM tickets_v2 WHERE project_id = ? AND manuscript_key = ?',
                (clean_pid, clean_ms),
            ).fetchall()
            for r in rows:
                existing_by_fp[str(r['dedupe_fingerprint'])] = self._hydrate_ticket(r)

        created_tickets: list[dict[str, Any]] = []
        deduplicated_tickets: list[dict[str, Any]] = []
        touched_tickets_by_id: dict[str, dict[str, Any]] = {}

        for cand in raw_candidates:
            fp = _compute_dedupe_fingerprint(
                section=cand['section'],
                paragraph_id=cand['paragraph_id'],
                triggered_rules=cand['triggered_rules'],
                verbatim_quote=cand['verbatim_quote'],
                title=cand['title'],
            )
            if fp in existing_by_fp:
                ex = existing_by_fp[fp]
                deduplicated_tickets.append(ex)
                touched_tickets_by_id[ex['ticket_id']] = ex
                continue
            tkt = self.create_ticket(
                project_id=clean_pid,
                manuscript_key=clean_ms,
                title=cand['title'],
                risk_level=cand['risk_level'],
                status=initial_status,
                section=cand['section'],
                paragraph_id=cand['paragraph_id'],
                verbatim_quote=cand['verbatim_quote'],
                triggered_rules=cand['triggered_rules'],
                supporting_evidence=cand['supporting_evidence'],
                counter_evidence=cand['counter_evidence'],
                expert_opinions=cand['expert_opinions'],
                uncertainty=cand['uncertainty'],
                revision_suggestion=cand['revision_suggestion'],
                evidence_verification_required=cand['evidence_verification_required'],
                requires_author_confirmation=True,
                actor='system',
                metadata={'source': cand['source']},
            )
            existing_by_fp[fp] = tkt
            created_tickets.append(tkt)
            touched_tickets_by_id[tkt['ticket_id']] = tkt

        # 3. Attach expert opinions / counter-reviews onto matching tickets or create standalone expert tickets
        all_project_tickets = list(existing_by_fp.values())
        for ex_item in expert_items:
            matched = self._find_matching_ticket_for_expert(ex_item, all_project_tickets)
            opinion_entry = self._build_expert_opinion_record(ex_item)
            counter_ev_items = self._extract_counter_evidence_from_expert(ex_item)

            if matched is not None:
                merged_opinions = list(matched['expert_opinions'])
                if opinion_entry not in merged_opinions:
                    merged_opinions.append(opinion_entry)
                merged_counter = list(matched['counter_evidence'])
                for ce in counter_ev_items:
                    if ce not in merged_counter:
                        merged_counter.append(ce)
                uncertainty_str = matched['uncertainty']
                if not uncertainty_str and ex_item.get('uncertainty'):
                    uncertainty_str = str(ex_item['uncertainty']).strip()
                with self._lock, self._connect() as conn:
                    conn.execute(
                        """
                        UPDATE tickets_v2 SET
                            expert_opinions_json = ?,
                            counter_evidence_json = ?,
                            uncertainty = ?,
                            updated_at = ?
                        WHERE ticket_id = ?
                        """,
                        (
                            json.dumps(merged_opinions, ensure_ascii=False),
                            json.dumps(merged_counter, ensure_ascii=False),
                            uncertainty_str,
                            _utc_now(),
                            matched['ticket_id'],
                        ),
                    )
                    updated = self._hydrate_ticket(
                        conn.execute('SELECT * FROM tickets_v2 WHERE ticket_id = ?', (matched['ticket_id'],)).fetchone()
                    )
                matched.update(updated)
                touched_tickets_by_id[updated['ticket_id']] = updated
            else:
                # Standalone expert issue — only create if substantive title/claim present
                title = str(
                    ex_item.get('title')
                    or ex_item.get('summary')
                    or ex_item.get('issue')
                    or ex_item.get('claim')
                    or ''
                ).strip()
                if not title:
                    continue
                sec = str(ex_item.get('section') or 'General').strip()
                pid_ref = str(ex_item.get('paragraph_id') or '').strip()
                quote = str(ex_item.get('verbatim_quote') or ex_item.get('quote') or '').strip()
                rules = _normalize_str_list(ex_item.get('triggered_rules') or ex_item.get('rule_ids') or ex_item.get('rule_id'))
                fp = _compute_dedupe_fingerprint(
                    section=sec,
                    paragraph_id=pid_ref,
                    triggered_rules=rules,
                    verbatim_quote=quote,
                    title=title,
                )
                if fp in existing_by_fp:
                    ex = existing_by_fp[fp]
                    deduplicated_tickets.append(ex)
                    touched_tickets_by_id[ex['ticket_id']] = ex
                    continue
                tkt = self.create_ticket(
                    project_id=clean_pid,
                    manuscript_key=clean_ms,
                    title=title,
                    risk_level=ex_item.get('risk_level') or ex_item.get('severity') or 'medium',
                    status=initial_status,
                    section=sec,
                    paragraph_id=pid_ref,
                    verbatim_quote=quote,
                    triggered_rules=rules or [f'EXPERT:{ex_item.get("expert_role", "panel")}'],
                    supporting_evidence=_normalize_item_list(ex_item.get('supporting_evidence') or ex_item.get('evidence')),
                    counter_evidence=counter_ev_items,
                    expert_opinions=[opinion_entry],
                    uncertainty=str(ex_item.get('uncertainty') or '').strip(),
                    revision_suggestion=str(ex_item.get('revision_suggestion') or ex_item.get('suggestion') or '').strip(),
                    evidence_verification_required=True,
                    requires_author_confirmation=True,
                    actor='system',
                    metadata={'source': f'expert:{ex_item.get("_bucket", "panel")}'},
                )
                existing_by_fp[fp] = tkt
                all_project_tickets.append(tkt)
                created_tickets.append(tkt)
                touched_tickets_by_id[tkt['ticket_id']] = tkt

        # 4. Auto-wire scientific dependencies across manuscript tickets
        self._wire_scientific_dependencies(clean_pid, list(existing_by_fp.values()))

        # 5. Run clustering & refresh hydrated tickets
        clustering = self.aggregate_and_cluster_tickets(clean_pid, persist_clusters=True)
        final_tickets = [
            t for t in self.list_tickets(clean_pid, manuscript_key=clean_ms, sort_by='risk')
            if t['ticket_id'] in touched_tickets_by_id
        ]
        return {
            'schema': SCHEMA_TICKET_V2,
            'project_id': clean_pid,
            'manuscript_key': clean_ms,
            'created_count': len(created_tickets),
            'deduplicated_count': len(deduplicated_tickets),
            'total_manuscript_tickets': len(existing_by_fp),
            'tickets': final_tickets,
            'clustering': clustering,
        }

    @staticmethod
    def _normalize_quality_candidate(raw: dict[str, Any], *, default_source: str) -> dict[str, Any]:
        anchors = raw.get('anchors') if isinstance(raw.get('anchors'), list) else []
        first_anchor = anchors[0] if anchors and isinstance(anchors[0], dict) else {}
        paragraph_id = str(
            raw.get('paragraph_id')
            or first_anchor.get('paragraph_id')
            or first_anchor.get('ref')
            or ''
        ).strip()
        verbatim_quote = str(
            raw.get('verbatim_quote')
            or raw.get('quote')
            or first_anchor.get('quote')
            or raw.get('excerpt')
            or ''
        ).strip()
        rules = _normalize_str_list(
            raw.get('triggered_rules')
            or raw.get('rule_ids')
            or raw.get('rule_id')
            or raw.get('check_id')
            or raw.get('risk_type')
        )
        title = str(
            raw.get('title')
            or raw.get('summary')
            or raw.get('message')
            or (rules[0] if rules else '科研质量核查问题')
        ).strip()
        section = str(raw.get('section') or raw.get('dimension') or first_anchor.get('section') or 'General').strip()
        risk_raw = raw.get('risk_level') or raw.get('severity') or 'medium'
        try:
            risk = _normalize_risk_level(risk_raw)
        except ValueError:
            risk = 'medium'

        supp = _normalize_item_list(raw.get('supporting_evidence') or raw.get('evidence'))
        if not supp and (verbatim_quote or paragraph_id):
            supp = [{
                'paragraph_id': paragraph_id,
                'section': section,
                'quote': verbatim_quote,
                'source': default_source,
            }]
        counter = _normalize_item_list(raw.get('counter_evidence'))
        uncertainty = str(
            raw.get('uncertainty')
            or raw.get('verification_boundary_label')
            or raw.get('verification_boundary')
            or ''
        ).strip()
        suggestion = str(
            raw.get('revision_suggestion')
            or raw.get('suggestion')
            or raw.get('action_hint')
            or raw.get('remediation')
            or ''
        ).strip()
        ev_req = raw.get('evidence_verification_required')
        if ev_req is None:
            # Default True for scientific/numeric/design/stat/figure/claim issues
            ev_req = True

        return {
            'title': title,
            'risk_level': risk,
            'section': section,
            'paragraph_id': paragraph_id,
            'verbatim_quote': verbatim_quote,
            'triggered_rules': rules or [f'QUALITY:{default_source.upper()}'],
            'supporting_evidence': supp,
            'counter_evidence': counter,
            'expert_opinions': _normalize_item_list(raw.get('expert_opinions')),
            'uncertainty': uncertainty,
            'revision_suggestion': suggestion,
            'evidence_verification_required': bool(ev_req),
            'source': default_source,
        }

    @staticmethod
    def _build_expert_opinion_record(ex_item: dict[str, Any]) -> dict[str, Any]:
        return {
            'expert_role': str(
                ex_item.get('expert_role')
                or ex_item.get('role')
                or ex_item.get('agent')
                or ex_item.get('_bucket')
                or 'expert'
            ),
            'stance': str(
                ex_item.get('stance')
                or ex_item.get('verdict')
                or ex_item.get('position')
                or ('counter' if ex_item.get('_bucket') == 'counter_reviews' else 'review')
            ),
            'summary': str(
                ex_item.get('summary')
                or ex_item.get('rationale')
                or ex_item.get('reasoning')
                or ex_item.get('argument')
                or ex_item.get('title')
                or ''
            ).strip(),
            'has_dispute': bool(ex_item.get('has_dispute') or ex_item.get('dispute') or ex_item.get('dissent')),
            'uncertainty': str(ex_item.get('uncertainty') or '').strip(),
        }

    @staticmethod
    def _extract_counter_evidence_from_expert(ex_item: dict[str, Any]) -> list[Any]:
        items = _normalize_item_list(ex_item.get('counter_evidence') or ex_item.get('counter_arguments'))
        if ex_item.get('_bucket') == 'counter_reviews' or str(ex_item.get('stance') or '').lower() in (
            'counter', 'oppose', 'refute', 'challenge', 'disagree'
        ):
            summary = str(ex_item.get('summary') or ex_item.get('argument') or ex_item.get('rationale') or '').strip()
            if summary:
                items.append({
                    'source': str(ex_item.get('expert_role') or 'counter_reviewer'),
                    'summary': summary,
                })
        return items

    @staticmethod
    def _find_matching_ticket_for_expert(
        ex_item: dict[str, Any],
        tickets: list[dict[str, Any]],
    ) -> dict[str, Any] | None:
        target_tid = str(ex_item.get('ticket_id') or '').strip()
        if target_tid:
            for t in tickets:
                if t['ticket_id'] == target_tid:
                    return t
        ex_pid = str(ex_item.get('paragraph_id') or '').strip()
        ex_rules = set(r.lower() for r in _normalize_str_list(
            ex_item.get('triggered_rules') or ex_item.get('rule_ids') or ex_item.get('rule_id')
        ))
        ex_tokens = _tokenize_for_similarity(
            f"{ex_item.get('title', '')} {ex_item.get('summary', '')} {ex_item.get('verbatim_quote', '')}"
        )
        best: tuple[float, dict[str, Any]] | None = None
        for t in tickets:
            score = 0.0
            if ex_pid and t['paragraph_id'] and ex_pid == t['paragraph_id']:
                score += 0.5
            t_rules = {r.lower() for r in t['triggered_rules']}
            if ex_rules and t_rules and (ex_rules & t_rules):
                score += 0.5
            t_tokens = _tokenize_for_similarity(f"{t['title']} {t['verbatim_quote']}")
            score += 0.4 * _jaccard_similarity(ex_tokens, t_tokens)
            if score >= 0.45 and (best is None or score > best[0]):
                best = (score, t)
        return best[1] if best else None

    def _wire_scientific_dependencies(self, project_id: str, tickets: list[dict[str, Any]]) -> None:
        """Deterministically link downstream conclusion/claim tickets to upstream methods/data/stat tickets."""
        if len(tickets) < 2:
            return
        upstream_ids: list[str] = []
        for t in tickets:
            sec = t['section'].lower()
            rules_blob = ' '.join(t['triggered_rules']).lower()
            if any(k in sec for k in ('method', 'result', 'data', 'table', 'figure', '方法', '结果', '实验')) or any(
                k in rules_blob for k in ('stat', 'num', 'sample', 'design', 'data', 'fig')
            ):
                upstream_ids.append(t['ticket_id'])

        if not upstream_ids:
            return

        with self._lock, self._connect() as conn:
            for t in tickets:
                sec = t['section'].lower()
                rules_blob = ' '.join(t['triggered_rules']).lower()
                is_downstream = (
                    any(k in sec for k in ('conclusion', 'discussion', 'abstract', '结论', '讨论', '摘要'))
                    or any(k in rules_blob for k in ('causal', 'claim', 'overgeneral', 'conclusion'))
                )
                if not is_downstream:
                    continue
                t_tokens = _tokenize_for_similarity(f"{t['title']} {t['verbatim_quote']}")
                new_deps = list(t['dependencies'])
                for up in tickets:
                    if up['ticket_id'] == t['ticket_id'] or up['ticket_id'] not in upstream_ids:
                        continue
                    up_tokens = _tokenize_for_similarity(f"{up['title']} {up['verbatim_quote']}")
                    sim = _jaccard_similarity(t_tokens, up_tokens)
                    if sim >= 0.12 or (up['risk_level'] in ('critical', 'high') and t['manuscript_key'] == up['manuscript_key']):
                        if up['ticket_id'] not in new_deps:
                            new_deps.append(up['ticket_id'])
                if new_deps != t['dependencies']:
                    conn.execute(
                        'UPDATE tickets_v2 SET dependencies_json = ?, updated_at = ? WHERE ticket_id = ? AND project_id = ?',
                        (json.dumps(new_deps, ensure_ascii=False), _utc_now(), t['ticket_id'], project_id),
                    )
                    t['dependencies'] = new_deps

    # -----------------------------------------------------------------------
    # Query, Filtering, Sorting & Aggregation / Clustering / Graph
    # -----------------------------------------------------------------------

    def list_tickets(
        self,
        project_id: str,
        *,
        status: str | list[str] | tuple[str, ...] | set[str] | None = None,
        risk_level: str | list[str] | tuple[str, ...] | set[str] | None = None,
        section: str | None = None,
        manuscript_key: str | None = None,
        awaiting_author_only: bool = False,
        has_expert_dispute: bool = False,
        sort_by: str = 'risk',
    ) -> list[dict[str, Any]]:
        clean_pid = _require_project_id(project_id)
        if sort_by not in ('risk', 'section', 'status', 'updated_at'):
            raise ValueError(f'无效的排序字段 sort_by={sort_by!r}，仅支持 risk/section/status/updated_at。')

        with self._lock, self._connect() as conn:
            if manuscript_key is not None and str(manuscript_key).strip():
                rows = conn.execute(
                    'SELECT * FROM tickets_v2 WHERE project_id = ? AND manuscript_key = ?',
                    (clean_pid, str(manuscript_key).strip()),
                ).fetchall()
            else:
                rows = conn.execute(
                    'SELECT * FROM tickets_v2 WHERE project_id = ?',
                    (clean_pid,),
                ).fetchall()

        tickets = [self._hydrate_ticket(r) for r in rows]

        if status is not None:
            allowed_statuses = {status} if isinstance(status, str) else set(status)
            tickets = [t for t in tickets if t['status'] in allowed_statuses]

        if risk_level is not None:
            allowed_risks = (
                {_normalize_risk_level(risk_level)}
                if isinstance(risk_level, str)
                else {_normalize_risk_level(r) for r in risk_level}
            )
            tickets = [t for t in tickets if t['risk_level'] in allowed_risks]

        if section is not None and str(section).strip():
            sec_norm = str(section).strip().lower()
            tickets = [t for t in tickets if sec_norm in str(t['section']).strip().lower()]

        if awaiting_author_only:
            tickets = [t for t in tickets if t['status'] == 'Awaiting Author']

        if has_expert_dispute:
            tickets = [t for t in tickets if _ticket_has_expert_dispute(t)]

        if sort_by == 'risk':
            tickets.sort(key=lambda t: (RISK_RANK_V2.get(t['risk_level'], 9), t['status'], t['ticket_id']))
        elif sort_by == 'section':
            tickets.sort(key=lambda t: (_section_sort_key(t['section']), RISK_RANK_V2.get(t['risk_level'], 9), t['ticket_id']))
        elif sort_by == 'status':
            tickets.sort(key=lambda t: (STATE_INDEX_V2.get(t['status'], 99), RISK_RANK_V2.get(t['risk_level'], 9), t['ticket_id']))
        elif sort_by == 'updated_at':
            tickets.sort(key=lambda t: (t['updated_at'], t['ticket_id']), reverse=True)

        return tickets

    def aggregate_and_cluster_tickets(
        self,
        project_id: str,
        *,
        similarity_threshold: float = 0.35,
        persist_clusters: bool = True,
    ) -> dict[str, Any]:
        """Cluster similar tickets by rule family / section / token Jaccard similarity
        and construct the ticket dependency & relation graph.
        """
        clean_pid = _require_project_id(project_id)
        tickets = self.list_tickets(clean_pid, sort_by='risk')
        n = len(tickets)
        parent = list(range(n))

        def find(x: int) -> int:
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        def union(a: int, b: int) -> None:
            ra, rb = find(a), find(b)
            if ra != rb:
                if ra < rb:
                    parent[rb] = ra
                else:
                    parent[ra] = rb

        token_sets = [
            _tokenize_for_similarity(
                f"{t['title']} {t['verbatim_quote']} {' '.join(t['triggered_rules'])}"
            )
            for t in tickets
        ]
        families = [_extract_rule_family(t['triggered_rules']) for t in tickets]
        similarity_edges: list[dict[str, Any]] = []

        for i in range(n):
            for j in range(i + 1, n):
                ti, tj = tickets[i], tickets[j]
                same_family = bool(families[i] and families[i] == families[j])
                same_section = bool(
                    ti['section'] and tj['section']
                    and ti['section'].strip().lower() == tj['section'].strip().lower()
                )
                jaccard = _jaccard_similarity(token_sets[i], token_sets[j])
                should_cluster = False
                reason = ''
                if same_family and (same_section or jaccard >= 0.15):
                    should_cluster = True
                    reason = 'shared_rule_family'
                elif same_section and jaccard >= similarity_threshold:
                    should_cluster = True
                    reason = 'same_section_high_similarity'
                elif jaccard >= max(0.5, similarity_threshold):
                    should_cluster = True
                    reason = 'high_token_similarity'

                if should_cluster:
                    union(i, j)
                    similarity_edges.append({
                        'source': ti['ticket_id'],
                        'target': tj['ticket_id'],
                        'type': 'similar_issue',
                        'reason': reason,
                        'similarity': round(jaccard, 4),
                    })

        groups: dict[int, list[int]] = defaultdict(list)
        for idx in range(n):
            groups[find(idx)].append(idx)

        clusters: list[dict[str, Any]] = []
        ticket_cluster_map: dict[str, str] = {}
        for cluster_num, (_, member_indices) in enumerate(sorted(groups.items(), key=lambda kv: kv[0]), start=1):
            member_tickets = [tickets[idx] for idx in member_indices]
            fam_counter = Counter(families[idx] for idx in member_indices if families[idx])
            dominant_family = fam_counter.most_common(1)[0][0] if fam_counter else 'GENERAL'
            cid = f'cls_{dominant_family.lower()}_{cluster_num:02d}'
            sections = sorted({t['section'] or 'General' for t in member_tickets})
            highest_risk = min(
                (t['risk_level'] for t in member_tickets),
                key=lambda r: RISK_RANK_V2.get(r, 9),
            )
            open_count = sum(1 for t in member_tickets if t['status'] not in FINALIZING_STATES)
            for t in member_tickets:
                ticket_cluster_map[t['ticket_id']] = cid
                t['cluster_id'] = cid
            clusters.append({
                'cluster_id': cid,
                'rule_family': dominant_family,
                'label': f'{dominant_family} ({", ".join(sections[:2])})',
                'sections': sections,
                'ticket_ids': [t['ticket_id'] for t in member_tickets],
                'size': len(member_tickets),
                'highest_risk': highest_risk,
                'open_count': open_count,
            })

        if persist_clusters and ticket_cluster_map:
            with self._lock, self._connect() as conn:
                for tid, cid in ticket_cluster_map.items():
                    conn.execute(
                        'UPDATE tickets_v2 SET cluster_id = ? WHERE ticket_id = ? AND project_id = ?',
                        (cid, tid, clean_pid),
                    )

        # Build nodes & edges graph
        ticket_ids_set = {t['ticket_id'] for t in tickets}
        nodes: list[dict[str, Any]] = []
        edges: list[dict[str, Any]] = list(similarity_edges)
        seen_edges: set[tuple[str, str, str]] = {
            (e['source'], e['target'], e['type']) for e in edges
        }

        by_section: dict[str, list[str]] = defaultdict(list)
        by_status: Counter[str] = Counter()
        by_risk: Counter[str] = Counter()
        by_paragraph: dict[str, list[str]] = defaultdict(list)

        for t in tickets:
            sec_key = t['section'] or 'General'
            by_section[sec_key].append(t['ticket_id'])
            by_status[t['status']] += 1
            by_risk[t['risk_level']] += 1
            if t['paragraph_id']:
                by_paragraph[t['paragraph_id']].append(t['ticket_id'])

            nodes.append({
                'id': t['ticket_id'],
                'ticket_id': t['ticket_id'],
                'title': t['title'],
                'status': t['status'],
                'status_label': t['status_label'],
                'risk_level': t['risk_level'],
                'section': sec_key,
                'paragraph_id': t['paragraph_id'],
                'cluster_id': t['cluster_id'],
                'triggered_rules': t['triggered_rules'],
                'has_expert_dispute': _ticket_has_expert_dispute(t),
            })
            for dep_id in t['dependencies']:
                if dep_id in ticket_ids_set:
                    ek = (t['ticket_id'], dep_id, 'depends_on')
                    if ek not in seen_edges:
                        seen_edges.add(ek)
                        edges.append({
                            'source': t['ticket_id'],
                            'target': dep_id,
                            'type': 'depends_on',
                            'reason': 'ticket_dependency',
                        })

        for pid_ref, tids in by_paragraph.items():
            if len(tids) < 2:
                continue
            for i in range(len(tids)):
                for j in range(i + 1, len(tids)):
                    ek = (tids[i], tids[j], 'same_paragraph')
                    if ek not in seen_edges:
                        seen_edges.add(ek)
                        edges.append({
                            'source': tids[i],
                            'target': tids[j],
                            'type': 'same_paragraph',
                            'paragraph_id': pid_ref,
                        })

        return {
            'schema': SCHEMA_TICKET_V2,
            'project_id': clean_pid,
            'total_tickets': len(tickets),
            'cluster_count': len(clusters),
            'nodes': nodes,
            'edges': edges,
            'clusters': clusters,
            'by_section': dict(sorted(by_section.items(), key=lambda kv: _section_sort_key(kv[0]))),
            'by_status': {s: by_status[s] for s in TICKET_STATES_V2 if by_status[s] > 0},
            'by_risk': {r: by_risk[r] for r in RISK_LEVELS_V2 if by_risk[r] > 0},
        }

    # -----------------------------------------------------------------------
    # Audit Log Query & SHA-256 Hash-Chain Verification
    # -----------------------------------------------------------------------

    def list_audit_log(
        self,
        project_id: str | None = None,
        *,
        ticket_id: str | None = None,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        cap = max(1, min(2000, int(limit)))
        clauses: list[str] = []
        params: list[Any] = []
        if project_id is not None:
            clauses.append('project_id = ?')
            params.append(_require_project_id(project_id))
        if ticket_id is not None and str(ticket_id).strip():
            clauses.append('ticket_id = ?')
            params.append(str(ticket_id).strip())
        where_sql = ('WHERE ' + ' AND '.join(clauses)) if clauses else ''
        params.append(cap)
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                f'SELECT * FROM ticket_audit_log {where_sql} ORDER BY seq ASC LIMIT ?',
                tuple(params),
            ).fetchall()
        return [
            {
                'seq': int(r['seq']),
                'audit_id': r['audit_id'],
                'ticket_id': r['ticket_id'],
                'project_id': r['project_id'],
                'action': r['action'],
                'actor': r['actor'],
                'from_status': r['from_status'],
                'to_status': r['to_status'],
                'note': r['note'],
                'payload': _safe_json_loads(r['payload_json'], {}),
                'created_at': r['created_at'],
                'prev_hash': r['prev_hash'],
                'entry_hash': r['entry_hash'],
            }
            for r in rows
        ]

    def verify_ticket_audit_chain(self, project_id: str | None = None) -> dict[str, Any]:
        """Verify SHA-256 hash chain across `ticket_audit_log` (per project or all projects)."""
        with self._lock, self._connect() as conn:
            if project_id is not None:
                clean_pid = _require_project_id(project_id)
                rows = conn.execute(
                    'SELECT * FROM ticket_audit_log WHERE project_id = ? ORDER BY seq ASC',
                    (clean_pid,),
                ).fetchall()
            else:
                rows = conn.execute(
                    'SELECT * FROM ticket_audit_log ORDER BY seq ASC'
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
                'ticket_id': r['ticket_id'],
                'project_id': pid,
                'action': r['action'],
                'actor': r['actor'],
                'from_status': r['from_status'],
                'to_status': r['to_status'],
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
            'schema': SCHEMA_TICKET_V2,
            'valid': len(broken_entries) == 0,
            'checked': len(rows),
            'broken_entries': broken_entries,
            'projects_checked': sorted(head_hashes.keys()),
            'head_hashes': head_hashes,
            'head_hash': single_head,
        }


# ---------------------------------------------------------------------------
# Module-Level Convenience Functions
# ---------------------------------------------------------------------------

def create_ticket(*, db_path: Path | str | None = None, **kwargs: Any) -> dict[str, Any]:
    return TicketWorkflowStoreV2(db_path).create_ticket(**kwargs)


def create_tickets_from_quality_and_experts(
    project_id: str,
    manuscript_key: str,
    quality_result: dict[str, Any] | None,
    expert_result: dict[str, Any] | None = None,
    *,
    initial_status: str = 'Awaiting Author',
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    return TicketWorkflowStoreV2(db_path).create_tickets_from_quality_and_experts(
        project_id,
        manuscript_key,
        quality_result,
        expert_result=expert_result,
        initial_status=initial_status,
    )


def transition_ticket(
    ticket_id: str,
    to_status: str,
    *,
    actor: str,
    note: str = '',
    evidence: Any = None,
    rejection_evidence: Any = None,
    recheck_receipt: dict[str, Any] | None = None,
    author_confirmed: bool = False,
    project_id: str | None = None,
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    return TicketWorkflowStoreV2(db_path).transition_ticket(
        ticket_id,
        to_status,
        actor=actor,
        note=note,
        evidence=evidence,
        rejection_evidence=rejection_evidence,
        recheck_receipt=recheck_receipt,
        author_confirmed=author_confirmed,
        project_id=project_id,
    )


def undo_last_transition(
    ticket_id: str,
    *,
    actor: str = 'author',
    note: str = '',
    project_id: str | None = None,
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    return TicketWorkflowStoreV2(db_path).undo_last_transition(
        ticket_id,
        actor=actor,
        note=note,
        project_id=project_id,
    )


def list_tickets(
    project_id: str,
    *,
    status: str | list[str] | tuple[str, ...] | set[str] | None = None,
    risk_level: str | list[str] | tuple[str, ...] | set[str] | None = None,
    section: str | None = None,
    manuscript_key: str | None = None,
    awaiting_author_only: bool = False,
    has_expert_dispute: bool = False,
    sort_by: str = 'risk',
    db_path: Path | str | None = None,
) -> list[dict[str, Any]]:
    return TicketWorkflowStoreV2(db_path).list_tickets(
        project_id,
        status=status,
        risk_level=risk_level,
        section=section,
        manuscript_key=manuscript_key,
        awaiting_author_only=awaiting_author_only,
        has_expert_dispute=has_expert_dispute,
        sort_by=sort_by,
    )


def aggregate_and_cluster_tickets(
    project_id: str,
    *,
    similarity_threshold: float = 0.35,
    persist_clusters: bool = True,
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    return TicketWorkflowStoreV2(db_path).aggregate_and_cluster_tickets(
        project_id,
        similarity_threshold=similarity_threshold,
        persist_clusters=persist_clusters,
    )


def submit_revision_and_recheck(
    ticket_id: str,
    *,
    revised_text: str,
    original_text: str,
    author_response: str = '',
    recheck_fn: Callable[[dict[str, Any], str, str, dict[str, Any]], dict[str, Any]] | None = None,
    actor: str = 'author',
    author_confirmed: bool = True,
    project_id: str | None = None,
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    return TicketWorkflowStoreV2(db_path).submit_revision_and_recheck(
        ticket_id,
        revised_text=revised_text,
        original_text=original_text,
        author_response=author_response,
        recheck_fn=recheck_fn,
        actor=actor,
        author_confirmed=author_confirmed,
        project_id=project_id,
    )


def verify_ticket_audit_chain(
    project_id: str | None = None,
    *,
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    return TicketWorkflowStoreV2(db_path).verify_ticket_audit_chain(project_id=project_id)
