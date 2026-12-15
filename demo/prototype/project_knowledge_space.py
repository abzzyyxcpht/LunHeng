# Copyright (c) 2026 LunHeng. Apache-2.0.
"""V7 Cross-Paper Project Knowledge Space & Research Memory Store (Section 6).

Extends `demo/.local/projects.sqlite3` in SQLite WAL mode (`PRAGMA busy_timeout=15000`,
guarded `PRAGMA journal_mode=WAL`) with TWO additive V7 tables while leaving every
V5 and V6 table completely untouched:
  - `project_knowledge_assets`: links manuscripts, versions, reference libraries,
    figure assets, reviewer comments, revisions, supplements, and research plans
    strictly scoped by `project_id`.
  - `project_research_memory`: stores structured research memory entries with
    strict `project_id` isolation and a HARD EPISTEMIC GATE:
      * Valid `memory_type`: `confirmed_fact`, `verified_evidence`, `open_issue`,
        `hypothesis`, `author_decision`, `revision_history`, `key_limitation`.
      * Valid `actor`: `author` | `agent` | `system`.
      * HARD GATE: Non-author actors (`agent` / `system`) can NEVER write or
        promote inferences into `confirmed_fact` (raises `PermissionError` by
        default, or explicitly downgrades to `hypothesis` with
        `verification_status='unverified'` when `downgrade_on_gate=True`).

Also provides the deterministic offline Cross-Manuscript Project Consistency Analyzer
(`analyze_cross_manuscript_consistency`) with mandatory 4-class difference classification:
  - `true_conflict`
  - `different_study_phase`
  - `different_cohort_or_sample`
  - `different_statistical_definition`

Strict zero-leak isolation: Project A's assets, memory, and cross-manuscript
analysis NEVER leak into Project B. 0 LLM calls, 0 external network calls.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import re
import sqlite3
from typing import Any
from uuid import uuid4

from .engine import digest

SCHEMA = 'lunheng.project-knowledge-space.v7'
DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / '.local' / 'projects.sqlite3'

HONESTY_NOTICE = (
    '项目知识空间与跨论文一致性分析严格按 project_id 物理隔离运行（0 次大模型调用，0 次联网请求）。'
    '研究记忆库执行硬性认识论门禁：仅 author 可写入或确认 confirmed_fact，'
    '模型/系统推断绝不能写入 confirmed_fact；跨稿件差异严格按 4 类语义边界归类，'
    '避免将不同研究阶段、不同队列或不同统计口径误报为真实冲突。'
)

VALID_ASSET_TYPES: tuple[str, ...] = (
    'manuscript',
    'manuscript_version',
    'reference_library',
    'figure_asset',
    'reviewer_comment',
    'revision',
    'supplement',
    'research_plan',
)

VALID_ASSET_STATUSES: tuple[str, ...] = ('active', 'archived', 'superseded')

VALID_MEMORY_TYPES: tuple[str, ...] = (
    'confirmed_fact',
    'verified_evidence',
    'open_issue',
    'hypothesis',
    'author_decision',
    'revision_history',
    'key_limitation',
)

VALID_ACTORS: tuple[str, ...] = ('author', 'agent', 'system')

VALID_VERIFICATION_STATUSES: tuple[str, ...] = (
    'author_confirmed',
    'deterministically_verified',
    'pending_verification',
    'unverified',
    'superseded',
    'rejected',
)

VALID_DIFFERENCE_CLASSIFICATIONS: tuple[str, ...] = (
    'true_conflict',
    'different_study_phase',
    'different_cohort_or_sample',
    'different_statistical_definition',
)

DIFFERENCE_CLASSIFICATION_LABELS: dict[str, str] = {
    'true_conflict': '真实冲突（同队列、同阶段、同统计口径下的无解释数值/结论矛盾）',
    'different_study_phase': '不同研究阶段差异（如先导/探索期 vs 验证/确证期）',
    'different_cohort_or_sample': '不同研究队列或样本子集差异（如小测试集 vs 大测试集、单中心 vs 多中心）',
    'different_statistical_definition': '不同统计指标定义差异（如 macro-F1 vs micro-F1、均值 vs 中位数、ITT vs PP）',
}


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


def _normalize_tags(tags: Any) -> list[str]:
    if tags is None:
        return []
    if isinstance(tags, str):
        raw = [p.strip() for p in tags.replace('，', ',').split(',')]
    elif isinstance(tags, (list, tuple)):
        raw = [str(x or '').strip() for x in tags]
    else:
        raise ValueError('tags 必须为字符串数组或逗号分隔字符串。')
    out: list[str] = []
    seen: set[str] = set()
    for item in raw:
        if not item:
            continue
        k = item.lower()
        if k not in seen:
            seen.add(k)
            out.append(item[:64])
        if len(out) >= 24:
            break
    return out


def _safe_json_loads(raw: Any, default: Any) -> Any:
    if not isinstance(raw, str) or not raw.strip():
        return default
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, type(default)) else default
    except ValueError:
        return default


def _safe_float(raw: Any) -> float | None:
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)):
        val = float(raw)
        return val if math.isfinite(val) else None
    text = str(raw).strip().replace(',', '').replace('−', '-')
    try:
        val = float(text)
        return val if math.isfinite(val) else None
    except ValueError:
        return None


def _excerpt(text: Any, limit: int = 200) -> str:
    cleaned = re.sub(r'\s+', ' ', str(text or '')).strip()
    return cleaned if len(cleaned) <= limit else cleaned[: limit - 1].rstrip() + '…'


# ===========================================================================
# 1. Persistent SQLite WAL Project Knowledge Space Store
# ===========================================================================

class ProjectKnowledgeSpaceStore:
    """SQLite WAL store for V7 project-isolated knowledge assets & research memory."""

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
        """Add ONLY the two additive V7 tables while preserving all V5/V6 tables untouched."""
        with self._connect() as conn:
            mode_row = conn.execute('PRAGMA journal_mode').fetchone()
            if not mode_row or str(mode_row[0]).lower() != 'wal':
                conn.execute('PRAGMA journal_mode=WAL')

            conn.execute(
                """CREATE TABLE IF NOT EXISTS project_knowledge_assets (
                    asset_id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    asset_type TEXT NOT NULL,
                    title TEXT NOT NULL,
                    version_label TEXT NOT NULL DEFAULT '',
                    parent_asset_id TEXT NOT NULL DEFAULT '',
                    session_id TEXT NOT NULL DEFAULT '',
                    source_uri TEXT NOT NULL DEFAULT '',
                    content_hash TEXT NOT NULL DEFAULT '',
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    document_json TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'active',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )"""
            )
            conn.execute(
                """CREATE TABLE IF NOT EXISTS project_research_memory (
                    memory_id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    memory_type TEXT NOT NULL,
                    title TEXT NOT NULL DEFAULT '',
                    content TEXT NOT NULL,
                    source_locator TEXT NOT NULL DEFAULT '',
                    source_asset_id TEXT NOT NULL DEFAULT '',
                    actor TEXT NOT NULL,
                    verification_status TEXT NOT NULL DEFAULT 'pending_verification',
                    tags_json TEXT NOT NULL DEFAULT '[]',
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )"""
            )
            conn.execute(
                'CREATE INDEX IF NOT EXISTS idx_v7_assets_project_type '
                'ON project_knowledge_assets(project_id, asset_type, updated_at DESC)'
            )
            conn.execute(
                'CREATE INDEX IF NOT EXISTS idx_v7_assets_project_parent '
                'ON project_knowledge_assets(project_id, parent_asset_id)'
            )
            conn.execute(
                'CREATE INDEX IF NOT EXISTS idx_v7_memory_project_type '
                'ON project_research_memory(project_id, memory_type, updated_at DESC)'
            )
            conn.execute(
                'CREATE INDEX IF NOT EXISTS idx_v7_memory_project_asset '
                'ON project_research_memory(project_id, source_asset_id)'
            )

    # -----------------------------------------------------------------------
    # Row Hydrators
    # -----------------------------------------------------------------------

    @staticmethod
    def _row_to_asset(row: sqlite3.Row, *, include_document: bool = False) -> dict[str, Any]:
        doc_raw = row['document_json'] or ''
        entry: dict[str, Any] = {
            'asset_id': row['asset_id'],
            'project_id': row['project_id'],
            'asset_type': row['asset_type'],
            'title': row['title'],
            'version_label': row['version_label'],
            'parent_asset_id': row['parent_asset_id'],
            'session_id': row['session_id'],
            'source_uri': row['source_uri'],
            'content_hash': row['content_hash'],
            'metadata': _safe_json_loads(row['metadata_json'], {}),
            'has_document': bool(doc_raw.strip()),
            'status': row['status'],
            'created_at': row['created_at'],
            'updated_at': row['updated_at'],
        }
        if include_document:
            entry['document'] = _safe_json_loads(doc_raw, {}) if doc_raw.strip() else None
        return entry

    @staticmethod
    def _row_to_memory(row: sqlite3.Row) -> dict[str, Any]:
        return {
            'memory_id': row['memory_id'],
            'project_id': row['project_id'],
            'memory_type': row['memory_type'],
            'title': row['title'],
            'content': row['content'],
            'source_locator': row['source_locator'],
            'source_asset_id': row['source_asset_id'],
            'actor': row['actor'],
            'verification_status': row['verification_status'],
            'tags': _safe_json_loads(row['tags_json'], []),
            'metadata': _safe_json_loads(row['metadata_json'], {}),
            'created_at': row['created_at'],
            'updated_at': row['updated_at'],
        }

    # -----------------------------------------------------------------------
    # Table 1 CRUD: project_knowledge_assets (Strict project_id Isolation)
    # -----------------------------------------------------------------------

    def register_asset(
        self,
        project_id: str,
        asset_type: str,
        title: str,
        *,
        version_label: str = '',
        parent_asset_id: str = '',
        session_id: str = '',
        source_uri: str = '',
        metadata: dict[str, Any] | None = None,
        document: dict[str, Any] | None = None,
        status: str = 'active',
        asset_id: str | None = None,
    ) -> dict[str, Any]:
        pid = _normalize_text(project_id, field='project_id', max_len=128, required=True)
        atype = _normalize_text(asset_type, field='asset_type', max_len=48, required=True).lower()
        if atype not in VALID_ASSET_TYPES:
            raise ValueError(f'无效的 asset_type：{atype}，仅支持 {", ".join(VALID_ASSET_TYPES)}。')
        clean_title = _normalize_text(title, field='资产标题', max_len=240, required=True)
        clean_ver = _normalize_text(version_label, field='版本标签', max_len=64)
        clean_parent = _normalize_text(parent_asset_id, field='父资产编号', max_len=128)
        clean_sid = _normalize_text(session_id, field='会话编号', max_len=128)
        clean_uri = _normalize_text(source_uri, field='来源路径', max_len=512)
        clean_status = _normalize_text(status or 'active', field='资产状态', max_len=32).lower()
        if clean_status not in VALID_ASSET_STATUSES:
            raise ValueError(f'无效的资产状态：{clean_status}。')
        if metadata is not None and not isinstance(metadata, dict):
            raise ValueError('metadata 必须为字典对象。')
        if document is not None and not isinstance(document, dict):
            raise ValueError('document 必须为字典对象。')

        meta_json = json.dumps(metadata or {}, ensure_ascii=False, allow_nan=False)
        doc_json = json.dumps(document, ensure_ascii=False, allow_nan=False) if document is not None else ''
        content_hash = digest(document) if document is not None else digest({'title': clean_title, 'uri': clean_uri, 'meta': metadata or {}})

        aid = _normalize_text(asset_id, field='asset_id', max_len=128) if asset_id else ('ast_' + uuid4().hex[:14])
        now = _utc_now()

        with self._connect() as conn:
            if clean_parent:
                prow = conn.execute(
                    'SELECT asset_id FROM project_knowledge_assets WHERE asset_id = ? AND project_id = ?',
                    (clean_parent, pid),
                ).fetchone()
                if prow is None:
                    raise ValueError('指定的 parent_asset_id 不存在于当前项目中（严禁跨项目关联资产）。')

            conn.execute(
                """INSERT INTO project_knowledge_assets (
                    asset_id, project_id, asset_type, title, version_label, parent_asset_id,
                    session_id, source_uri, content_hash, metadata_json, document_json,
                    status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    aid, pid, atype, clean_title, clean_ver, clean_parent,
                    clean_sid, clean_uri, content_hash, meta_json, doc_json,
                    clean_status, now, now,
                ),
            )
            row = conn.execute(
                'SELECT * FROM project_knowledge_assets WHERE asset_id = ? AND project_id = ?',
                (aid, pid),
            ).fetchone()
        assert row is not None
        return self._row_to_asset(row, include_document=bool(document is not None))

    def list_assets(
        self,
        project_id: str,
        *,
        asset_type: str | None = None,
        status: str | None = None,
        include_document: bool = False,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        pid = _normalize_text(project_id, field='project_id', max_len=128, required=True)
        clauses = ['project_id = ?']
        params: list[Any] = [pid]
        if asset_type:
            atype = str(asset_type).strip().lower()
            if atype not in VALID_ASSET_TYPES:
                raise ValueError(f'无效的 asset_type：{atype}。')
            clauses.append('asset_type = ?')
            params.append(atype)
        if status:
            st = str(status).strip().lower()
            if st not in VALID_ASSET_STATUSES:
                raise ValueError(f'无效的 status：{st}。')
            clauses.append('status = ?')
            params.append(st)
        lim = max(1, min(int(limit), 1000))
        params.append(lim)

        with self._connect() as conn:
            rows = conn.execute(
                f"""SELECT * FROM project_knowledge_assets
                    WHERE {' AND '.join(clauses)}
                    ORDER BY updated_at DESC, created_at DESC
                    LIMIT ?""",
                params,
            ).fetchall()
        return [self._row_to_asset(r, include_document=include_document) for r in rows]

    def get_asset(
        self,
        project_id: str,
        asset_id: str,
        *,
        include_document: bool = True,
    ) -> dict[str, Any] | None:
        pid = _normalize_text(project_id, field='project_id', max_len=128, required=True)
        aid = _normalize_text(asset_id, field='asset_id', max_len=128, required=True)
        with self._connect() as conn:
            row = conn.execute(
                'SELECT * FROM project_knowledge_assets WHERE project_id = ? AND asset_id = ?',
                (pid, aid),
            ).fetchone()
        return self._row_to_asset(row, include_document=include_document) if row is not None else None

    def update_asset(
        self,
        project_id: str,
        asset_id: str,
        **fields: Any,
    ) -> dict[str, Any]:
        pid = _normalize_text(project_id, field='project_id', max_len=128, required=True)
        aid = _normalize_text(asset_id, field='asset_id', max_len=128, required=True)
        allowed = {'title', 'version_label', 'session_id', 'source_uri', 'metadata', 'document', 'status'}
        unknown = set(fields) - allowed
        if unknown:
            raise ValueError('包含不支持更新的资产字段：' + ', '.join(sorted(unknown)))

        with self._connect() as conn:
            row = conn.execute(
                'SELECT * FROM project_knowledge_assets WHERE project_id = ? AND asset_id = ?',
                (pid, aid),
            ).fetchone()
            if row is None:
                raise ValueError('找不到当前项目下的指定资产。')

            updates: list[str] = []
            params: list[Any] = []
            if 'title' in fields and fields['title'] is not None:
                updates.append('title = ?')
                params.append(_normalize_text(fields['title'], field='资产标题', max_len=240, required=True))
            if 'version_label' in fields and fields['version_label'] is not None:
                updates.append('version_label = ?')
                params.append(_normalize_text(fields['version_label'], field='版本标签', max_len=64))
            if 'session_id' in fields and fields['session_id'] is not None:
                updates.append('session_id = ?')
                params.append(_normalize_text(fields['session_id'], field='会话编号', max_len=128))
            if 'source_uri' in fields and fields['source_uri'] is not None:
                updates.append('source_uri = ?')
                params.append(_normalize_text(fields['source_uri'], field='来源路径', max_len=512))
            if 'status' in fields and fields['status'] is not None:
                st = str(fields['status']).strip().lower()
                if st not in VALID_ASSET_STATUSES:
                    raise ValueError(f'无效的资产状态：{st}。')
                updates.append('status = ?')
                params.append(st)
            if 'metadata' in fields and fields['metadata'] is not None:
                if not isinstance(fields['metadata'], dict):
                    raise ValueError('metadata 必须为字典对象。')
                updates.append('metadata_json = ?')
                params.append(json.dumps(fields['metadata'], ensure_ascii=False, allow_nan=False))
            if 'document' in fields and fields['document'] is not None:
                if not isinstance(fields['document'], dict):
                    raise ValueError('document 必须为字典对象。')
                updates.append('document_json = ?')
                params.append(json.dumps(fields['document'], ensure_ascii=False, allow_nan=False))
                updates.append('content_hash = ?')
                params.append(digest(fields['document']))

            if updates:
                updates.append('updated_at = ?')
                params.append(_utc_now())
                params.extend([pid, aid])
                conn.execute(
                    f"UPDATE project_knowledge_assets SET {', '.join(updates)} WHERE project_id = ? AND asset_id = ?",
                    params,
                )
            updated = conn.execute(
                'SELECT * FROM project_knowledge_assets WHERE project_id = ? AND asset_id = ?',
                (pid, aid),
            ).fetchone()
        assert updated is not None
        return self._row_to_asset(updated, include_document='document' in fields)

    def delete_asset(self, project_id: str, asset_id: str) -> bool:
        pid = _normalize_text(project_id, field='project_id', max_len=128, required=True)
        aid = _normalize_text(asset_id, field='asset_id', max_len=128, required=True)
        with self._connect() as conn:
            cur = conn.execute(
                'DELETE FROM project_knowledge_assets WHERE project_id = ? AND asset_id = ?',
                (pid, aid),
            )
            return cur.rowcount > 0

    # -----------------------------------------------------------------------
    # Table 2 CRUD: project_research_memory + HARD EPISTEMIC GATE
    # -----------------------------------------------------------------------

    def add_memory(
        self,
        project_id: str,
        memory_type: str,
        content: str,
        *,
        actor: str = 'author',
        source_locator: str = '',
        source_asset_id: str = '',
        verification_status: str | None = None,
        title: str = '',
        tags: list[str] | str | None = None,
        metadata: dict[str, Any] | None = None,
        downgrade_on_gate: bool = False,
    ) -> dict[str, Any]:
        """Write a project-scoped research memory entry with HARD EPISTEMIC GATE.

        If `actor != 'author'` attempts to write `memory_type == 'confirmed_fact'`:
          - By default (`downgrade_on_gate=False`): raises `PermissionError`.
          - When `downgrade_on_gate=True`: explicitly downgrades `memory_type`
            to `'hypothesis'`, sets `verification_status='unverified'`, and
            records audit metadata (`epistemic_gate_downgraded=True`).
        """
        pid = _normalize_text(project_id, field='project_id', max_len=128, required=True)
        mtype = _normalize_text(memory_type, field='memory_type', max_len=48, required=True).lower()
        if mtype not in VALID_MEMORY_TYPES:
            raise ValueError(f'无效的 memory_type：{mtype}，仅支持 {", ".join(VALID_MEMORY_TYPES)}。')
        clean_actor = _normalize_text(actor, field='actor', max_len=32, required=True).lower()
        if clean_actor not in VALID_ACTORS:
            raise ValueError(f'无效的 actor：{clean_actor}，仅支持 {", ".join(VALID_ACTORS)}。')
        clean_content = _normalize_text(content, field='记忆内容', max_len=8000, required=True)
        clean_title = _normalize_text(title, field='记忆标题', max_len=240)
        clean_locator = _normalize_text(source_locator, field='source_locator', max_len=240)
        clean_asset = _normalize_text(source_asset_id, field='source_asset_id', max_len=128)
        clean_tags = _normalize_tags(tags)
        if metadata is not None and not isinstance(metadata, dict):
            raise ValueError('metadata 必须为字典对象。')
        meta_copy = dict(metadata or {})

        # HARD EPISTEMIC GATE: Models/system can NEVER write inferences into confirmed_fact!
        if mtype == 'confirmed_fact' and clean_actor != 'author':
            if not downgrade_on_gate:
                raise PermissionError(
                    f'认识论门禁拒绝：执行者 actor="{clean_actor}" 禁止直接写入 confirmed_fact；'
                    '模型或系统推断只能记为 hypothesis / open_issue / verified_evidence，'
                    '必须经由作者 (actor="author") 亲自审签确认后方可升格为 confirmed_fact。'
                )
            meta_copy['epistemic_gate_downgraded'] = True
            meta_copy['requested_memory_type'] = 'confirmed_fact'
            meta_copy['downgrade_reason'] = f'actor="{clean_actor}" cannot write confirmed_fact; downgraded to hypothesis'
            mtype = 'hypothesis'
            verification_status = 'unverified'

        if verification_status is None:
            if mtype == 'confirmed_fact':
                vstatus = 'author_confirmed'
            elif clean_actor == 'system' and mtype == 'verified_evidence':
                vstatus = 'deterministically_verified'
            elif clean_actor == 'agent':
                vstatus = 'unverified'
            else:
                vstatus = 'pending_verification'
        else:
            vstatus = _normalize_text(verification_status, field='verification_status', max_len=48, required=True).lower()
            if vstatus not in VALID_VERIFICATION_STATUSES:
                raise ValueError(f'无效的 verification_status：{vstatus}。')
            if vstatus == 'author_confirmed' and clean_actor != 'author':
                raise PermissionError(f'认识论门禁拒绝：actor="{clean_actor}" 不可设置 verification_status="author_confirmed"。')

        mid = 'mem_' + uuid4().hex[:14]
        now = _utc_now()

        with self._connect() as conn:
            if clean_asset:
                arow = conn.execute(
                    'SELECT asset_id FROM project_knowledge_assets WHERE asset_id = ? AND project_id = ?',
                    (clean_asset, pid),
                ).fetchone()
                if arow is None:
                    raise ValueError('指定的 source_asset_id 不存在于当前项目中（严禁跨项目引用资产）。')

            conn.execute(
                """INSERT INTO project_research_memory (
                    memory_id, project_id, memory_type, title, content,
                    source_locator, source_asset_id, actor, verification_status,
                    tags_json, metadata_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    mid, pid, mtype, clean_title, clean_content,
                    clean_locator, clean_asset, clean_actor, vstatus,
                    json.dumps(clean_tags, ensure_ascii=False),
                    json.dumps(meta_copy, ensure_ascii=False, allow_nan=False),
                    now, now,
                ),
            )
            row = conn.execute(
                'SELECT * FROM project_research_memory WHERE memory_id = ? AND project_id = ?',
                (mid, pid),
            ).fetchone()
        assert row is not None
        return self._row_to_memory(row)

    def list_memories(
        self,
        project_id: str,
        *,
        memory_type: str | None = None,
        actor: str | None = None,
        verification_status: str | None = None,
        source_asset_id: str | None = None,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        pid = _normalize_text(project_id, field='project_id', max_len=128, required=True)
        clauses = ['project_id = ?']
        params: list[Any] = [pid]
        if memory_type:
            mtype = str(memory_type).strip().lower()
            if mtype not in VALID_MEMORY_TYPES:
                raise ValueError(f'无效的 memory_type：{mtype}。')
            clauses.append('memory_type = ?')
            params.append(mtype)
        if actor:
            act = str(actor).strip().lower()
            if act not in VALID_ACTORS:
                raise ValueError(f'无效的 actor：{act}。')
            clauses.append('actor = ?')
            params.append(act)
        if verification_status:
            vs = str(verification_status).strip().lower()
            if vs not in VALID_VERIFICATION_STATUSES:
                raise ValueError(f'无效的 verification_status：{vs}。')
            clauses.append('verification_status = ?')
            params.append(vs)
        if source_asset_id:
            clauses.append('source_asset_id = ?')
            params.append(str(source_asset_id).strip())

        lim = max(1, min(int(limit), 1000))
        params.append(lim)

        with self._connect() as conn:
            rows = conn.execute(
                f"""SELECT * FROM project_research_memory
                    WHERE {' AND '.join(clauses)}
                    ORDER BY updated_at DESC, created_at DESC
                    LIMIT ?""",
                params,
            ).fetchall()
        return [self._row_to_memory(r) for r in rows]

    def get_memory(self, project_id: str, memory_id: str) -> dict[str, Any] | None:
        pid = _normalize_text(project_id, field='project_id', max_len=128, required=True)
        mid = _normalize_text(memory_id, field='memory_id', max_len=128, required=True)
        with self._connect() as conn:
            row = conn.execute(
                'SELECT * FROM project_research_memory WHERE project_id = ? AND memory_id = ?',
                (pid, mid),
            ).fetchone()
        return self._row_to_memory(row) if row is not None else None

    def update_memory(
        self,
        project_id: str,
        memory_id: str,
        *,
        actor: str,
        memory_type: str | None = None,
        content: str | None = None,
        title: str | None = None,
        source_locator: str | None = None,
        verification_status: str | None = None,
        tags: list[str] | str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        pid = _normalize_text(project_id, field='project_id', max_len=128, required=True)
        mid = _normalize_text(memory_id, field='memory_id', max_len=128, required=True)
        clean_actor = _normalize_text(actor, field='actor', max_len=32, required=True).lower()
        if clean_actor not in VALID_ACTORS:
            raise ValueError(f'无效的 actor：{clean_actor}。')

        with self._connect() as conn:
            row = conn.execute(
                'SELECT * FROM project_research_memory WHERE project_id = ? AND memory_id = ?',
                (pid, mid),
            ).fetchone()
            if row is None:
                raise ValueError('找不到当前项目下的指定研究记忆。')

            cur_type = str(row['memory_type'])
            target_type = str(memory_type).strip().lower() if memory_type is not None else cur_type
            if target_type not in VALID_MEMORY_TYPES:
                raise ValueError(f'无效的 memory_type：{target_type}。')

            # HARD EPISTEMIC GATE on update & promotion
            if (target_type == 'confirmed_fact' or cur_type == 'confirmed_fact') and clean_actor != 'author':
                raise PermissionError(
                    f'认识论门禁拒绝：actor="{clean_actor}" 无权将记录升格或修改为 confirmed_fact。'
                )
            if verification_status is not None:
                vs = str(verification_status).strip().lower()
                if vs not in VALID_VERIFICATION_STATUSES:
                    raise ValueError(f'无效的 verification_status：{vs}。')
                if vs == 'author_confirmed' and clean_actor != 'author':
                    raise PermissionError(f'认识论门禁拒绝：actor="{clean_actor}" 无权设置 author_confirmed。')
            else:
                vs = None

            updates: list[str] = []
            params: list[Any] = []
            if memory_type is not None:
                updates.append('memory_type = ?')
                params.append(target_type)
            if content is not None:
                updates.append('content = ?')
                params.append(_normalize_text(content, field='记忆内容', max_len=8000, required=True))
            if title is not None:
                updates.append('title = ?')
                params.append(_normalize_text(title, field='记忆标题', max_len=240))
            if source_locator is not None:
                updates.append('source_locator = ?')
                params.append(_normalize_text(source_locator, field='source_locator', max_len=240))
            if vs is not None:
                updates.append('verification_status = ?')
                params.append(vs)
            if tags is not None:
                updates.append('tags_json = ?')
                params.append(json.dumps(_normalize_tags(tags), ensure_ascii=False))
            if metadata is not None:
                if not isinstance(metadata, dict):
                    raise ValueError('metadata 必须为字典对象。')
                updates.append('metadata_json = ?')
                params.append(json.dumps(metadata, ensure_ascii=False, allow_nan=False))

            if updates:
                updates.append('updated_at = ?')
                params.append(_utc_now())
                params.extend([pid, mid])
                conn.execute(
                    f"UPDATE project_research_memory SET {', '.join(updates)} WHERE project_id = ? AND memory_id = ?",
                    params,
                )
            updated = conn.execute(
                'SELECT * FROM project_research_memory WHERE project_id = ? AND memory_id = ?',
                (pid, mid),
            ).fetchone()
        assert updated is not None
        return self._row_to_memory(updated)

    def confirm_memory_as_author(
        self,
        project_id: str,
        memory_id: str,
        *,
        actor: str = 'author',
        note: str = '',
    ) -> dict[str, Any]:
        """Promote an existing memory item to `confirmed_fact` — strictly author-only."""
        clean_actor = str(actor or '').strip().lower()
        if clean_actor != 'author':
            raise PermissionError(
                f'认识论门禁拒绝：仅 author 可确认升格为 confirmed_fact（当前 actor="{clean_actor}"）。'
            )
        existing = self.get_memory(project_id, memory_id)
        if existing is None:
            raise ValueError('找不到当前项目下的指定研究记忆。')
        meta = dict(existing.get('metadata') or {})
        meta['confirmed_by_author_at'] = _utc_now()
        meta['previous_memory_type'] = existing['memory_type']
        if note.strip():
            meta['author_confirmation_note'] = note.strip()[:500]
        return self.update_memory(
            project_id,
            memory_id,
            actor='author',
            memory_type='confirmed_fact',
            verification_status='author_confirmed',
            metadata=meta,
        )

    def delete_memory(self, project_id: str, memory_id: str) -> bool:
        pid = _normalize_text(project_id, field='project_id', max_len=128, required=True)
        mid = _normalize_text(memory_id, field='memory_id', max_len=128, required=True)
        with self._connect() as conn:
            cur = conn.execute(
                'DELETE FROM project_research_memory WHERE project_id = ? AND memory_id = ?',
                (pid, mid),
            )
            return cur.rowcount > 0

    def get_project_knowledge_overview(self, project_id: str) -> dict[str, Any]:
        pid = _normalize_text(project_id, field='project_id', max_len=128, required=True)
        assets = self.list_assets(pid, include_document=False, limit=500)
        memories = self.list_memories(pid, limit=500)
        asset_counts = {t: 0 for t in VALID_ASSET_TYPES}
        for a in assets:
            asset_counts[a['asset_type']] = asset_counts.get(a['asset_type'], 0) + 1
        mem_counts = {t: 0 for t in VALID_MEMORY_TYPES}
        actor_counts = {a: 0 for a in VALID_ACTORS}
        for m in memories:
            mem_counts[m['memory_type']] = mem_counts.get(m['memory_type'], 0) + 1
            actor_counts[m['actor']] = actor_counts.get(m['actor'], 0) + 1
        return {
            'schema': SCHEMA,
            'project_id': pid,
            'asset_count': len(assets),
            'asset_counts_by_type': asset_counts,
            'assets': assets,
            'memory_count': len(memories),
            'memory_counts_by_type': mem_counts,
            'memory_counts_by_actor': actor_counts,
            'memories': memories,
            'isolation_verified': True,
            'honesty_notice': HONESTY_NOTICE,
        }

    def analyze_cross_manuscript_consistency(
        self,
        project_id: str,
        manuscripts: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Run deterministic cross-manuscript consistency analysis strictly scoped to `project_id`."""
        return analyze_cross_manuscript_consistency(project_id, manuscripts=manuscripts, store=self)


# ===========================================================================
# 2. Cross-Manuscript Project Consistency Analyzer (4-Class Classification)
# ===========================================================================

_PHASE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ('pilot', re.compile(r'\b(?:pilot(?:\s+(?:phase|study|cohort|v1))?|phase\s*(?:i|1)\b|preliminary\s+(?:phase|study)|discovery\s+(?:phase|cohort)|feasibility\s+(?:phase|study))\b|先导阶段|先导研究|预实验|探索阶段|初步阶段|一期', re.I)),
    ('validation', re.compile(r'\b(?:validation\s+(?:phase|study|stage|v2)|phase\s*(?:ii|iii|2|3)\b|confirmatory\s+(?:phase|study|trial)|replication\s+(?:phase|study)|follow[- ]?up\s+(?:phase|study))\b|验证阶段|确证阶段|二期|三期|随访阶段', re.I)),
)

_COHORT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ('small_test_set', re.compile(r'\b(?:small\s+test\s+set|mini\s+test\s+set|reduced\s+test\s+set|sub[- ]?sample|subset\s+of|held[- ]?out\s+subset)\b|小测试集|抽样子集|小规模测试集', re.I)),
    ('large_test_set', re.compile(r'\b(?:large\s+test\s+set|full\s+test\s+set|full\s+cohort|entire\s+(?:dataset|cohort)|complete\s+cohort|expanded\s+test\s+set)\b|大测试集|全量测试集|全队列|完整队列', re.I)),
    ('internal_cohort', re.compile(r'\b(?:internal\s+(?:cohort|validation|test\s+set)|development\s+cohort|training\s+cohort)\b|内部队列|内部验证集', re.I)),
    ('external_cohort', re.compile(r'\b(?:external\s+(?:cohort|validation|test\s+set)|independent\s+(?:cohort|validation))\b|外部队列|外部验证集|独立外部队列', re.I)),
    ('pediatric', re.compile(r'\b(?:pediatric|paediatric|children|adolescent)\b|儿童|儿科|青少年', re.I)),
    ('adult', re.compile(r'\b(?:adult\s+(?:patients?|cohort|population|subjects?)|adults)\b|成人|成年患者', re.I)),
    ('elderly', re.compile(r'\b(?:elderly|geriatric|older\s+adults?)\b|老年患者|老年人群', re.I)),
    ('icu', re.compile(r'\b(?:ICU|intensive\s+care|critically\s+ill)\b|重症监护|ICU患者', re.I)),
    ('outpatient', re.compile(r'\b(?:outpatients?|ambulatory)\b|门诊患者|门诊队列', re.I)),
    ('single_center', re.compile(r'\b(?:single[- ]?center(?:ed)?|single[- ]?site)\b|单中心', re.I)),
    ('multi_center', re.compile(r'\b(?:multi[- ]?center(?:ed)?|multi[- ]?site)\b|多中心', re.I)),
    ('subgroup', re.compile(r'\b(?:subgroup|stratum|high[- ]?risk\s+subgroup|low[- ]?risk\s+subgroup)\b|亚组|高危亚组', re.I)),
)

_POPULATION_KEYS = {'pediatric', 'adult', 'elderly', 'icu', 'outpatient', 'single_center', 'multi_center'}

_DEF_PATTERNS: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    ('f1', 'macro_f1', re.compile(r'\bmacro[- ]?f1\b|宏平均\s*F1', re.I)),
    ('f1', 'micro_f1', re.compile(r'\bmicro[- ]?f1\b|微平均\s*F1', re.I)),
    ('f1', 'weighted_f1', re.compile(r'\bweighted[- ]?f1\b|加权\s*F1', re.I)),
    ('central', 'mean', re.compile(r'\bmean\b|均值|平均值', re.I)),
    ('central', 'median', re.compile(r'\bmedian\b|中位数', re.I)),
    ('trial_set', 'itt', re.compile(r'\b(?:intention[- ]?to[- ]?treat|ITT)\b|意向性分析', re.I)),
    ('trial_set', 'per_protocol', re.compile(r'\b(?:per[- ]?protocol|PP\s+analysis)\b|符合方案集', re.I)),
    ('adjustment', 'adjusted', re.compile(r'\b(?:adjusted|aOR|aHR|aRR|multivariable[- ]?adjusted)\b|校正后|多因素校正', re.I)),
    ('adjustment', 'unadjusted', re.compile(r'\b(?:unadjusted|crude)\b|未校正|粗效应', re.I)),
    ('auc', 'auroc', re.compile(r'\b(?:AUROC|ROC[- ]?AUC)\b', re.I)),
    ('auc', 'auprc', re.compile(r'\b(?:AUPRC|PR[- ]?AUC)\b', re.I)),
    ('corr', 'pearson', re.compile(r'\bpearson\b|皮尔逊', re.I)),
    ('corr', 'spearman', re.compile(r'\bspearman\b|斯皮尔曼', re.I)),
)

_RE_SAMPLE_N = re.compile(
    r'(?:(?<![A-Za-z])[Nn]\s*=\s*(\d+(?:,\d{3})*)\b|'
    r'\b(\d+(?:,\d{3})*)\s+(?:patients?|subjects?|participants?|cases?|samples?|records?|examples?)\b|'
    r'(\d+(?:,\d{3})*)\s*(?:例|名|条)(?:患者|受试者|参与者|病例|样本|记录))'
)

_RE_EXPLAINED_SHIFT = re.compile(
    r'(?:\b(?:expanded\s+from|increased\s+from|updated\s+after|after\s+excluding|after\s+removing|'
    r'additional\s+(?:patients?|samples?)\s+recruited|fixed\s+data\s+leakage|revised\s+from|'
    r'compared\s+to\s+v1)\b|'
    r'扩充样本|新增纳入|剔除异常值后|修复数据泄漏后|相比初稿修订)',
    re.I,
)

_RE_METRIC_CLAUSES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ('f1', re.compile(r'\b(?:(?P<sub>macro|micro|weighted)[- ]?)?f1(?:[- ]?score)?\s*(?:=|of|was|is|:|reached|achieved)?\s*(?P<val>\d+(?:\.\d+)?)\s*(?P<pct>[%％])?', re.I)),
    ('accuracy', re.compile(r'(?:\b(?:(?P<sub>top[- ]?1|top[- ]?5)\s+)?(?:accuracy|acc)\b|准确率|正确率)\s*(?:=|of|was|is|:|为|达到)?\s*(?P<val>\d+(?:\.\d+)?)\s*(?P<pct>[%％])?', re.I)),
    ('auc', re.compile(r'\b(?P<sub>AUROC|ROC[- ]?AUC|AUPRC|PR[- ]?AUC|AUC)\b\s*(?:=|of|was|is|:|reached|achieved)?\s*(?P<val>\d+(?:\.\d+)?)\s*(?P<pct>[%％])?', re.I)),
    ('central_age', re.compile(r'\b(?P<sub>mean|median)\s+age\s*(?:=|of|was|is|:)?\s*(?P<val>\d+(?:\.\d+)?)|(?:(?P<sub_zh>均值|中位数)年龄|年龄(?P<sub_zh2>均值|中位数))\s*(?:为|=|:)?\s*(?P<val_zh>\d+(?:\.\d+)?)', re.I)),
    ('central_score', re.compile(r'\b(?P<sub>mean|median)\s+(?:score|outcome|value|survival|response)\s*(?:=|of|was|is|:)?\s*(?P<val>\d+(?:\.\d+)?)', re.I)),
    ('or_hr', re.compile(r'\b(?P<sub>aOR|OR|aHR|HR|aRR|RR)\b\s*(?:=|of|was|is|:)?\s*(?P<val>\d+(?:\.\d+)?)', re.I)),
    ('correlation', re.compile(r'(?:(?P<sub>Pearson|Spearman)(?:\'s)?\s+)?(?<![A-Za-z])(?:r|rho)\s*=\s*(?P<val>-?0?\.\d+)', re.I)),
)

_RE_DATA_SOURCES = re.compile(
    r'\b(?:MIMIC-?(?:III|IV|3|4)|UK\s+Biobank|TCGA|GEO\s*GSE\d+|QASPER|SQuAD|ImageNet|CIFAR-?(?:10|100)|'
    r'PubMedQA|GLUE|MNIST|Hospital\s+[A-Z0-9]+|Site[- ][A-Z0-9]+|Center\s+[A-Z0-9]+|Registry\s+[A-Z0-9]+)\b|'
    r'(?:医院[A-Z0-9一二三甲乙丙]|中心[A-Z0-9一二三]|公开数据库\s*[A-Za-z0-9_-]+)',
    re.I,
)

_RE_METHOD_SIGNALS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ('design:RCT', re.compile(r'\b(?:randomized\s+controlled\s+trial|\bRCT\b|double[- ]?blind\s+randomized)\b|随机对照试验', re.I)),
    ('design:retrospective', re.compile(r'\bretrospective\s+(?:cohort|study|analysis)\b|回顾性(?:研究|队列|分析)', re.I)),
    ('design:prospective', re.compile(r'\bprospective\s+(?:cohort|study|trial)\b|前瞻性(?:研究|队列)', re.I)),
    ('design:cross_sectional', re.compile(r'\bcross[- ]?sectional\b|横断面研究', re.I)),
    ('model:Cox', re.compile(r'\bcox\s+(?:proportional\s+hazards?|regression)\b|Cox\s*回归', re.I)),
    ('model:logistic_regression', re.compile(r'\blogistic\s+regression\b|逻辑回归', re.I)),
    ('model:transformer_llm', re.compile(r'\b(?:BERT|RoBERTa|GPT|Transformer|LLaMA|LED)\b', re.I)),
    ('model:tree_ensemble', re.compile(r'\b(?:XGBoost|LightGBM|Random\s+Forest)\b|随机森林', re.I)),
)

_RE_SELF_CITE_PHRASE = re.compile(
    r'\b(?:our\s+(?:previous|prior|earlier)\s+(?:work|study|paper|findings?|results?)|'
    r'we\s+previously\s+(?:showed|demonstrated|reported|established)|as\s+in\s+our\s+earlier\s+work)\b|'
    r'我们(?:前期|此前|先前|早期)(?:研究|工作|论文)|课题组前期',
    re.I,
)

_STOPWORDS = {
    'the', 'and', 'for', 'with', 'that', 'this', 'from', 'were', 'was', 'are', 'have',
    'has', 'our', 'their', 'into', 'using', 'used', 'based', 'study', 'paper', 'results',
    'show', 'shows', 'showed', 'model', 'data', 'also', 'which', 'than', 'more', 'been',
}


def _detect_tags(text: str, patterns: tuple[tuple[str, re.Pattern[str]], ...]) -> set[str]:
    found: set[str] = set()
    for key, pat in patterns:
        if pat.search(text):
            found.add(key)
    return found


def _detect_def_tags(text: str) -> dict[str, set[str]]:
    found: dict[str, set[str]] = {}
    for family, subtype, pat in _DEF_PATTERNS:
        if pat.search(text):
            found.setdefault(family, set()).add(subtype)
    return found


def _tokenize_for_similarity(text: str) -> set[str]:
    tokens = re.findall(r'[a-z]{3,}|[\u4e00-\u9fff]{2,}', text.lower())
    return {t for t in tokens if t not in _STOPWORDS}


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    inter = len(a & b)
    union = len(a | b)
    return inter / union if union else 0.0


def _normalize_manuscript_input(
    project_id: str,
    item: dict[str, Any],
    idx: int,
) -> dict[str, Any]:
    if not isinstance(item, dict):
        raise ValueError(f'第 {idx} 篇稿件条目必须为字典对象。')
    if item.get('project_id') and str(item['project_id']).strip() != project_id:
        raise ValueError(
            f'跨项目隔离拦截：稿件「{item.get("title") or idx}」属于项目 {item.get("project_id")}，'
            f'不得混入项目 {project_id} 的跨稿件分析。'
        )
    if isinstance(item.get('document'), dict):
        doc = item['document']
        meta = _as_dict(item.get('metadata'))
    elif isinstance(item.get('manuscript'), dict):
        doc = item
        meta = _as_dict(item.get('metadata'))
    else:
        raise ValueError(f'第 {idx} 篇稿件缺少有效的 manuscript/document 结构。')

    ms = _as_dict(doc.get('manuscript'))
    title = str(item.get('title') or ms.get('title') or f'Manuscript_{idx}').strip()
    version_label = str(item.get('version_label') or meta.get('version_label') or '').strip()
    asset_id = str(item.get('asset_id') or item.get('id') or f'ms_{idx:02d}').strip()
    study_phase = str(item.get('study_phase') or meta.get('study_phase') or '').strip().lower()
    cohort = str(item.get('cohort') or meta.get('cohort') or '').strip().lower()
    authors_raw = item.get('authors') or meta.get('authors') or ms.get('authors') or []
    authors = [str(a).strip() for a in _as_list(authors_raw) if str(a).strip()]
    return {
        'id': asset_id,
        'title': title,
        'version_label': version_label,
        'explicit_phase': study_phase,
        'explicit_cohort': cohort,
        'authors': authors,
        'document': doc,
    }


def _extract_manuscript_profile(entry: dict[str, Any]) -> dict[str, Any]:
    doc = entry['document']
    ms = _as_dict(doc.get('manuscript'))
    exp = _as_dict(doc.get('experiment'))
    paragraphs = [
        p for p in _as_list(ms.get('paragraphs'))
        if isinstance(p, dict) and isinstance(p.get('id'), str) and p['id'].strip()
    ]
    para_by_id = {p['id']: p for p in paragraphs}

    doc_phase_tags: set[str] = set()
    if entry['explicit_phase']:
        doc_phase_tags.add(entry['explicit_phase'])
    doc_phase_tags |= _detect_tags(f"{entry['title']} {entry['version_label']}", _PHASE_PATTERNS)

    doc_cohort_tags: set[str] = set()
    if entry['explicit_cohort']:
        doc_cohort_tags.add(entry['explicit_cohort'])
    doc_cohort_tags |= _detect_tags(f"{entry['title']} {entry['version_label']}", _COHORT_PATTERNS)

    sample_sizes: list[dict[str, Any]] = []
    results: list[dict[str, Any]] = []
    methods: set[str] = set()
    method_locators: dict[str, str] = {}
    data_sources: set[str] = set()
    data_source_locators: dict[str, str] = {}
    self_cite_hits: list[dict[str, Any]] = []

    for s in _as_list(exp.get('sites')):
        if str(s).strip():
            data_sources.add(str(s).strip())
            data_source_locators.setdefault(str(s).strip(), 'experiment.sites')

    for p in paragraphs:
        pid = p['id']
        if p.get('kind') in ('heading', 'reference', 'code'):
            continue
        text = str(p.get('text') or '')
        p_phase = _detect_tags(text, _PHASE_PATTERNS)
        p_cohort = _detect_tags(text, _COHORT_PATTERNS)
        p_defs = _detect_def_tags(text)
        doc_phase_tags |= p_phase
        doc_cohort_tags |= p_cohort
        explained = bool(_RE_EXPLAINED_SHIFT.search(text))

        # Sample sizes
        for m in _RE_SAMPLE_N.finditer(text):
            raw = (m.group(1) or m.group(2) or m.group(3) or '').replace(',', '')
            if raw.isdigit():
                val = int(raw)
                if val > 0:
                    sample_sizes.append({
                        'value': val,
                        'locator': pid,
                        'phase_tags': sorted(p_phase),
                        'cohort_tags': sorted(p_cohort),
                        'explained': explained,
                        'excerpt': _excerpt(text, 180),
                    })

        # Headline results
        for metric_key, pat in _RE_METRIC_CLAUSES:
            for m in pat.finditer(text):
                gd = m.groupdict()
                raw_v = gd.get('val') or gd.get('val_zh')
                val = _safe_float(raw_v)
                if val is None:
                    continue
                is_pct = bool(gd.get('pct'))
                norm_val = val / 100.0 if (is_pct or (metric_key in ('f1', 'accuracy', 'auc') and val > 1.0)) else val
                sub_raw = (gd.get('sub') or gd.get('sub_zh') or gd.get('sub_zh2') or '').strip().lower()
                sub_norm = _normalize_subtype(metric_key, sub_raw, p_defs)
                results.append({
                    'metric': metric_key,
                    'subtype': sub_norm,
                    'value': val,
                    'normalized_value': norm_val,
                    'is_percent': is_pct,
                    'locator': pid,
                    'phase_tags': sorted(p_phase),
                    'cohort_tags': sorted(p_cohort),
                    'def_tags': {k: sorted(v) for k, v in p_defs.items()},
                    'explained': explained,
                    'excerpt': _excerpt(text, 180),
                })

        # Methods
        for mkey, mpat in _RE_METHOD_SIGNALS:
            if mpat.search(text):
                methods.add(mkey)
                method_locators.setdefault(mkey, pid)

        # Data sources
        for dm in _RE_DATA_SOURCES.finditer(text):
            ds = re.sub(r'\s+', ' ', dm.group(0)).strip()
            data_sources.add(ds)
            data_source_locators.setdefault(ds, pid)

        # Explicit self-citation phrases
        sm = _RE_SELF_CITE_PHRASE.search(text)
        if sm:
            self_cite_hits.append({
                'locator': pid,
                'matched': sm.group(0),
                'tokens': _tokenize_for_similarity(text),
                'excerpt': _excerpt(text, 180),
            })

    # Structured test_rows fallback for sample size
    test_rows = _as_list(exp.get('test_rows'))
    if test_rows and not sample_sizes:
        sample_sizes.append({
            'value': len(test_rows),
            'locator': 'experiment.test_rows',
            'phase_tags': sorted(doc_phase_tags),
            'cohort_tags': sorted(doc_cohort_tags),
            'explained': False,
            'excerpt': f'experiment.test_rows count = {len(test_rows)}',
        })

    # Citations extraction
    author_surnames = {
        a.split()[-1].lower()
        for a in entry['authors']
        if a.strip() and len(a.split()[-1]) >= 2
    }
    citations: list[dict[str, Any]] = []
    for ref in _as_list(doc.get('references')):
        if not isinstance(ref, dict):
            continue
        doi = str(ref.get('doi') or '').strip().lower()
        rtitle = str(ref.get('title') or '').strip()
        canon_key = f'doi:{doi}' if doi else (f'title:{re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", rtitle.lower())}' if rtitle else f'id:{ref.get("id", "")}')
        ref_authors_raw = ref.get('authors')
        if isinstance(ref_authors_raw, list):
            ref_authors_str = ', '.join(str(x) for x in ref_authors_raw)
        else:
            ref_authors_str = str(ref_authors_raw or '')
        ref_pid = str(ref.get('paragraph_id') or '').strip()
        citing_text = str(para_by_id.get(ref_pid, {}).get('text') or '') if ref_pid else ''
        is_self = bool(ref.get('is_self_citation'))
        if not is_self and author_surnames:
            low_ra = ref_authors_str.lower()
            if any(sn in low_ra for sn in author_surnames):
                is_self = True
        if not is_self and citing_text and _RE_SELF_CITE_PHRASE.search(citing_text):
            is_self = True
        citations.append({
            'canonical_key': canon_key,
            'ref_id': str(ref.get('id') or ''),
            'title': rtitle,
            'doi': doi,
            'authors': ref_authors_str,
            'year': ref.get('year'),
            'paragraph_id': ref_pid,
            'is_self_citation': is_self,
            'citing_excerpt': _excerpt(citing_text, 180),
            'citing_tokens': _tokenize_for_similarity(citing_text),
        })

    return {
        'id': entry['id'],
        'title': entry['title'],
        'version_label': entry['version_label'],
        'phase_tags': sorted(doc_phase_tags),
        'cohort_tags': sorted(doc_cohort_tags),
        'population_tags': sorted(doc_cohort_tags & _POPULATION_KEYS),
        'sample_sizes': sample_sizes,
        'results': results,
        'methods': sorted(methods),
        'method_locators': method_locators,
        'data_sources': sorted(data_sources),
        'data_source_locators': data_source_locators,
        'citations': citations,
        'self_cite_hits': self_cite_hits,
    }


def _normalize_subtype(metric_key: str, sub_raw: str, p_defs: dict[str, set[str]]) -> str:
    if metric_key == 'f1':
        if 'macro' in sub_raw or 'macro_f1' in p_defs.get('f1', set()):
            return 'macro_f1'
        if 'micro' in sub_raw or 'micro_f1' in p_defs.get('f1', set()):
            return 'micro_f1'
        if 'weighted' in sub_raw or 'weighted_f1' in p_defs.get('f1', set()):
            return 'weighted_f1'
        return 'f1_unspecified'
    if metric_key == 'auc':
        if 'auprc' in sub_raw or 'pr' in sub_raw or 'auprc' in p_defs.get('auc', set()):
            return 'auprc'
        return 'auroc'
    if metric_key in ('central_age', 'central_score'):
        if sub_raw in ('median', '中位数') or 'median' in p_defs.get('central', set()):
            return 'median'
        return 'mean'
    if metric_key == 'or_hr':
        parts: list[str] = []
        if sub_raw.startswith('a') or 'adjusted' in p_defs.get('adjustment', set()):
            parts.append('adjusted')
        elif 'unadjusted' in p_defs.get('adjustment', set()):
            parts.append('unadjusted')
        if 'itt' in p_defs.get('trial_set', set()):
            parts.append('itt')
        elif 'per_protocol' in p_defs.get('trial_set', set()):
            parts.append('per_protocol')
        base = sub_raw.lstrip('a') or 'ratio'
        return f"{base}:{'+'.join(parts)}" if parts else base
    if metric_key == 'correlation':
        if 'spearman' in sub_raw or 'spearman' in p_defs.get('corr', set()):
            return 'spearman'
        if 'pearson' in sub_raw or 'pearson' in p_defs.get('corr', set()):
            return 'pearson'
        return 'corr_unspecified'
    if metric_key == 'accuracy':
        if 'itt' in p_defs.get('trial_set', set()):
            return 'itt'
        if 'per_protocol' in p_defs.get('trial_set', set()):
            return 'per_protocol'
        return sub_raw.replace(' ', '') or 'accuracy_generic'
    return sub_raw or 'generic'


def _classify_difference(
    *,
    phase_a: set[str],
    phase_b: set[str],
    cohort_a: set[str],
    cohort_b: set[str],
    def_a: str | None = None,
    def_b: str | None = None,
    def_tags_a: dict[str, set[str]] | None = None,
    def_tags_b: dict[str, set[str]] | None = None,
) -> tuple[str, str]:
    """Mandatory 4-class deterministic difference classifier."""
    # 1. different_statistical_definition
    if def_a and def_b and def_a != def_b:
        # Ignore trivial unspecified vs generic pairs
        unspec = {'f1_unspecified', 'corr_unspecified', 'generic', 'accuracy_generic'}
        if not (def_a in unspec or def_b in unspec):
            return (
                'different_statistical_definition',
                f'两稿统计定义口径不同（{def_a} vs {def_b}），属于定义差异而非同口径矛盾。',
            )
    if def_tags_a and def_tags_b:
        for fam in set(def_tags_a) & set(def_tags_b):
            sa = set(def_tags_a[fam])
            sb = set(def_tags_b[fam])
            if sa and sb and sa.isdisjoint(sb):
                return (
                    'different_statistical_definition',
                    f'两稿统计口径不同（{fam}: {", ".join(sorted(sa))} vs {", ".join(sorted(sb))}）。',
                )

    # 2. different_study_phase
    if phase_a and phase_b and phase_a.isdisjoint(phase_b):
        return (
            'different_study_phase',
            f'两稿明确处于不同研究阶段（{", ".join(sorted(phase_a))} vs {", ".join(sorted(phase_b))}）。',
        )
    if (phase_a and not phase_b) or (phase_b and not phase_a):
        explicit_one = phase_a or phase_b
        if 'pilot' in explicit_one or 'validation' in explicit_one:
            return (
                'different_study_phase',
                f'其中一稿明确标注研究阶段（{", ".join(sorted(explicit_one))}），两稿分属不同阶段。',
            )

    # 3. different_cohort_or_sample
    if cohort_a and cohort_b and cohort_a.isdisjoint(cohort_b):
        return (
            'different_cohort_or_sample',
            f'两稿对应不同研究队列或样本子集（{", ".join(sorted(cohort_a))} vs {", ".join(sorted(cohort_b))}）。',
        )
    # One specifies a distinct subset qualifier (e.g., small_test_set/external_cohort/subgroup) while the other does not
    subset_markers = {'small_test_set', 'large_test_set', 'external_cohort', 'internal_cohort', 'subgroup', 'pediatric', 'elderly', 'icu', 'outpatient'}
    diff_sub = (cohort_a ^ cohort_b) & subset_markers
    if diff_sub:
        return (
            'different_cohort_or_sample',
            f'两稿存在明确队列/子集限定差异（差异标签：{", ".join(sorted(diff_sub))}）。',
        )

    # 4. true_conflict
    return (
        'true_conflict',
        '两稿在同队列、同研究阶段与同统计定义口径下出现未作解释的数值或声明矛盾，属于真实冲突。',
    )


def _is_version_pair(prof_a: dict[str, Any], prof_b: dict[str, Any]) -> bool:
    if prof_a['version_label'] and prof_b['version_label'] and prof_a['version_label'] != prof_b['version_label']:
        return True
    toks_a = _tokenize_for_similarity(prof_a['title'])
    toks_b = _tokenize_for_similarity(prof_b['title'])
    return _jaccard(toks_a, toks_b) >= 0.6


def analyze_cross_manuscript_consistency(
    project_id: str,
    manuscripts: list[dict[str, Any]] | None = None,
    *,
    store: ProjectKnowledgeSpaceStore | None = None,
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Compare multiple manuscripts/versions strictly within ONE project_id.

    Compares: study population/subjects, sample sizes, methods, data sources,
    headline results, shared citations (flagging excessive duplicate self-citation),
    and unexplained numeric shifts across versions. Every difference receives
    the mandatory 4-class `difference_classification`.
    """
    pid = _normalize_text(project_id, field='project_id', max_len=128, required=True)

    normalized_entries: list[dict[str, Any]] = []
    if manuscripts is not None:
        if not isinstance(manuscripts, list):
            raise ValueError('manuscripts 必须为稿件列表或 None。')
        for idx, raw in enumerate(manuscripts, start=1):
            normalized_entries.append(_normalize_manuscript_input(pid, raw, idx))
    else:
        active_store = store or ProjectKnowledgeSpaceStore(db_path=db_path)
        assets = active_store.list_assets(pid, include_document=True, limit=200)
        ms_assets = [
            a for a in assets
            if a['asset_type'] in ('manuscript', 'manuscript_version', 'revision')
            and isinstance(a.get('document'), dict)
            and isinstance(a['document'].get('manuscript'), dict)
        ]
        for idx, asset in enumerate(ms_assets, start=1):
            normalized_entries.append(
                _normalize_manuscript_input(
                    pid,
                    {
                        'asset_id': asset['asset_id'],
                        'project_id': asset['project_id'],
                        'title': asset['title'],
                        'version_label': asset['version_label'],
                        'metadata': asset['metadata'],
                        'document': asset['document'],
                    },
                    idx,
                )
            )

    profiles = [_extract_manuscript_profile(e) for e in normalized_entries]
    differences: list[dict[str, Any]] = []
    diff_seq = 0

    def add_diff(
        dimension: str,
        classification: str,
        prof_a: dict[str, Any],
        prof_b: dict[str, Any],
        loc_a: str,
        loc_b: str,
        val_a: Any,
        val_b: Any,
        excerpt_a: str,
        excerpt_b: str,
        explanation: str,
        recommendation: str,
        severity_override: str | None = None,
    ) -> None:
        nonlocal diff_seq
        assert classification in VALID_DIFFERENCE_CLASSIFICATIONS
        diff_seq += 1
        sev = severity_override or ('high' if classification == 'true_conflict' else 'info')
        differences.append({
            'diff_id': f'xms_{dimension}_{diff_seq:02d}',
            'dimension': dimension,
            'difference_classification': classification,
            'classification_label': DIFFERENCE_CLASSIFICATION_LABELS[classification],
            'severity': sev,
            'manuscript_a': {
                'id': prof_a['id'],
                'title': prof_a['title'],
                'version_label': prof_a['version_label'],
                'locator': loc_a,
                'value': val_a,
                'excerpt': excerpt_a,
            },
            'manuscript_b': {
                'id': prof_b['id'],
                'title': prof_b['title'],
                'version_label': prof_b['version_label'],
                'locator': loc_b,
                'value': val_b,
                'excerpt': excerpt_b,
            },
            'explanation': explanation,
            'recommendation': recommendation,
        })

    # Pairwise cross-manuscript comparisons
    for i in range(len(profiles)):
        for j in range(i + 1, len(profiles)):
            pa, pb = profiles[i], profiles[j]
            is_ver_pair = _is_version_pair(pa, pb)
            phase_a_doc = set(pa['phase_tags'])
            phase_b_doc = set(pb['phase_tags'])
            cohort_a_doc = set(pa['cohort_tags'])
            cohort_b_doc = set(pb['cohort_tags'])

            # A. Sample sizes comparison
            if pa['sample_sizes'] and pb['sample_sizes']:
                sa = pa['sample_sizes'][0]
                sb = pb['sample_sizes'][0]
                if sa['value'] != sb['value']:
                    pa_tags = set(sa['phase_tags']) | phase_a_doc
                    pb_tags = set(sb['phase_tags']) | phase_b_doc
                    ca_tags = set(sa['cohort_tags']) | cohort_a_doc
                    cb_tags = set(sb['cohort_tags']) | cohort_b_doc
                    cls, cls_reason = _classify_difference(
                        phase_a=pa_tags, phase_b=pb_tags,
                        cohort_a=ca_tags, cohort_b=cb_tags,
                    )
                    dim_name = 'version_numeric_shift' if (is_ver_pair and cls == 'true_conflict' and not (sa['explained'] or sb['explained'])) else 'sample_size'
                    add_diff(
                        dim_name, cls, pa, pb,
                        sa['locator'], sb['locator'], sa['value'], sb['value'],
                        sa['excerpt'], sb['excerpt'],
                        f'样本量存在差异（{sa["value"]} vs {sb["value"]}）。{cls_reason}',
                        '若为同一队列，请核对并统一两稿样本量；若因新增样本或剔除标准变化，请在修订稿中显式说明变更原因。'
                        if cls == 'true_conflict'
                        else '建议在跨稿件引用时显式注明对应研究阶段或队列限定，避免读者混淆。',
                    )

            # B. Headline results comparison (matching canonical metric families)
            res_a_by_metric: dict[str, list[dict[str, Any]]] = {}
            res_b_by_metric: dict[str, list[dict[str, Any]]] = {}
            for r in pa['results']:
                res_a_by_metric.setdefault(r['metric'], []).append(r)
            for r in pb['results']:
                res_b_by_metric.setdefault(r['metric'], []).append(r)

            for metric_key in sorted(set(res_a_by_metric) & set(res_b_by_metric)):
                ra = res_a_by_metric[metric_key][0]
                rb = res_b_by_metric[metric_key][0]
                tol = 0.005 if metric_key in ('f1', 'accuracy', 'auc', 'correlation') else 0.05
                if abs(ra['normalized_value'] - rb['normalized_value']) > tol:
                    pa_tags = set(ra['phase_tags']) | phase_a_doc
                    pb_tags = set(rb['phase_tags']) | phase_b_doc
                    ca_tags = set(ra['cohort_tags']) | cohort_a_doc
                    cb_tags = set(rb['cohort_tags']) | cohort_b_doc
                    cls, cls_reason = _classify_difference(
                        phase_a=pa_tags, phase_b=pb_tags,
                        cohort_a=ca_tags, cohort_b=cb_tags,
                        def_a=ra['subtype'], def_b=rb['subtype'],
                        def_tags_a={k: set(v) for k, v in ra['def_tags'].items()},
                        def_tags_b={k: set(v) for k, v in rb['def_tags'].items()},
                    )
                    dim_name = 'version_numeric_shift' if (is_ver_pair and cls == 'true_conflict' and not (ra['explained'] or rb['explained'])) else 'headline_result'
                    add_diff(
                        dim_name, cls, pa, pb,
                        ra['locator'], rb['locator'],
                        f"{metric_key}({ra['subtype']})={ra['value']}{'%' if ra['is_percent'] else ''}",
                        f"{metric_key}({rb['subtype']})={rb['value']}{'%' if rb['is_percent'] else ''}",
                        ra['excerpt'], rb['excerpt'],
                        f'核心结果指标 {metric_key} 数值不同（{ra["value"]} vs {rb["value"]}）。{cls_reason}',
                        '请核对实验脚本与版本改动记录，消除无解释的跨版本数值漂移，或在修订说明中给出计算依据。'
                        if cls == 'true_conflict'
                        else '两稿指标差异由明确阶段/队列/统计定义导致，建议在正文中清晰标注指标口径名称。',
                    )

            # C. Study population / subjects comparison
            pop_a = set(pa['population_tags'])
            pop_b = set(pb['population_tags'])
            if pop_a and pop_b and pop_a.isdisjoint(pop_b):
                add_diff(
                    'study_population',
                    'different_cohort_or_sample',
                    pa, pb,
                    pa['sample_sizes'][0]['locator'] if pa['sample_sizes'] else 'manuscript',
                    pb['sample_sizes'][0]['locator'] if pb['sample_sizes'] else 'manuscript',
                    sorted(pop_a), sorted(pop_b),
                    pa['title'], pb['title'],
                    f'两稿研究人群/中心特征不同（{", ".join(sorted(pop_a))} vs {", ".join(sorted(pop_b))}）。',
                    '跨稿件引用彼此结果时请显式标明目标人群差异，避免将单中心或特定人群结果直接等同。',
                )

            # D. Methods / Study Design comparison
            design_a = {m for m in pa['methods'] if m.startswith('design:')}
            design_b = {m for m in pb['methods'] if m.startswith('design:')}
            if design_a and design_b and design_a.isdisjoint(design_b):
                cls, cls_reason = _classify_difference(
                    phase_a=phase_a_doc, phase_b=phase_b_doc,
                    cohort_a=cohort_a_doc, cohort_b=cohort_b_doc,
                )
                ma_key = sorted(design_a)[0]
                mb_key = sorted(design_b)[0]
                add_diff(
                    'method', cls, pa, pb,
                    pa['method_locators'].get(ma_key, 'manuscript'),
                    pb['method_locators'].get(mb_key, 'manuscript'),
                    sorted(design_a), sorted(design_b),
                    f'方法设计：{", ".join(sorted(design_a))}',
                    f'方法设计：{", ".join(sorted(design_b))}',
                    f'两稿研究设计表述不一致（{sorted(design_a)} vs {sorted(design_b)}）。{cls_reason}',
                    '若两稿基于同一研究，请统一研究设计描述（如回顾性 vs 前瞻性/RCT）；若分属不同阶段，请在引言中厘清关系。',
                )

            # E. Data sources comparison
            ds_a = set(pa['data_sources'])
            ds_b = set(pb['data_sources'])
            if ds_a and ds_b and ds_a.isdisjoint(ds_b):
                # Distinct named datasets/sites indicate different cohorts unless same version family claiming identical study
                cls = 'different_cohort_or_sample'
                if is_ver_pair and not (cohort_a_doc ^ cohort_b_doc) and not (phase_a_doc ^ phase_b_doc):
                    cls = 'true_conflict'
                dsa_key = sorted(ds_a)[0]
                dsb_key = sorted(ds_b)[0]
                add_diff(
                    'data_source', cls, pa, pb,
                    pa['data_source_locators'].get(dsa_key, 'manuscript'),
                    pb['data_source_locators'].get(dsb_key, 'manuscript'),
                    sorted(ds_a), sorted(ds_b),
                    f'数据来源：{", ".join(sorted(ds_a))}',
                    f'数据来源：{", ".join(sorted(ds_b))}',
                    f'两稿声明的数据来源不同（{", ".join(sorted(ds_a))} vs {", ".join(sorted(ds_b))}）。',
                    '核对两稿是否使用不同来源队列或存在版本间数据源名称不一致。',
                )

    # F. Shared citations & excessive duplicate self-citation detection
    citation_index: dict[str, list[tuple[dict[str, Any], dict[str, Any]]]] = {}
    for prof in profiles:
        for cit in prof['citations']:
            citation_index.setdefault(cit['canonical_key'], []).append((prof, cit))

    shared_citation_records: list[dict[str, Any]] = []
    excessive_self_cite_alerts: list[dict[str, Any]] = []

    for ckey, occs in sorted(citation_index.items()):
        distinct_ms = {p['id'] for p, _ in occs}
        if len(distinct_ms) < 2 and len(occs) < 2:
            continue
        is_self = any(c['is_self_citation'] for _, c in occs)
        sample_cit = occs[0][1]
        max_claim_overlap = 0.0
        overlapping_pair: tuple[tuple[dict[str, Any], dict[str, Any]], tuple[dict[str, Any], dict[str, Any]]] | None = None
        for idx_a in range(len(occs)):
            for idx_b in range(idx_a + 1, len(occs)):
                if occs[idx_a][0]['id'] == occs[idx_b][0]['id']:
                    continue
                sim = _jaccard(occs[idx_a][1]['citing_tokens'], occs[idx_b][1]['citing_tokens'])
                if sim >= max_claim_overlap:
                    max_claim_overlap = sim
                    overlapping_pair = (occs[idx_a], occs[idx_b])

        excessive = bool(
            is_self and len(distinct_ms) >= 2 and (max_claim_overlap >= 0.40 or len(occs) >= 3)
        )
        rec = {
            'canonical_key': ckey,
            'title': sample_cit['title'],
            'doi': sample_cit['doi'],
            'authors': sample_cit['authors'],
            'is_self_citation': is_self,
            'manuscript_ids': sorted(distinct_ms),
            'occurrence_count': len(occs),
            'max_claim_overlap': round(max_claim_overlap, 3),
            'excessive_duplicate_self_citation': excessive,
        }
        shared_citation_records.append(rec)

        if excessive and overlapping_pair is not None:
            (pa_c, ca), (pb_c, cb) = overlapping_pair
            excessive_self_cite_alerts.append(rec)
            add_diff(
                'shared_citation',
                'true_conflict',
                pa_c, pb_c,
                ca['paragraph_id'] or ca['ref_id'],
                cb['paragraph_id'] or cb['ref_id'],
                f"self-cite:{sample_cit['title'] or ckey}",
                f"overlap={max_claim_overlap:.2f}",
                ca['citing_excerpt'],
                cb['citing_excerpt'],
                f'检测到同一项目的多个稿件重复过度自引同一文献「{sample_cit["title"] or ckey}」以支撑高度重叠的同一主张（语义词重合度 {max_claim_overlap:.2f}），存在冗余自引或切香肠发表风险。',
                '核查是否需要合并重复论述、补充独立第三方文献支撑，避免在多篇关联稿件中重复自引同一主张。',
                severity_override='medium',
            )

    # Also detect prose-only repeated self-citation phrases with high claim overlap across manuscripts
    if not excessive_self_cite_alerts and len(profiles) >= 2:
        for i in range(len(profiles)):
            for j in range(i + 1, len(profiles)):
                pa, pb = profiles[i], profiles[j]
                for ha in pa['self_cite_hits']:
                    for hb in pb['self_cite_hits']:
                        sim = _jaccard(ha['tokens'], hb['tokens'])
                        if sim >= 0.45:
                            alert_rec = {
                                'canonical_key': f'prose_self_cite:{ha["locator"]}:{hb["locator"]}',
                                'title': '正文显式自引表述重叠',
                                'doi': '',
                                'authors': '',
                                'is_self_citation': True,
                                'manuscript_ids': [pa['id'], pb['id']],
                                'occurrence_count': 2,
                                'max_claim_overlap': round(sim, 3),
                                'excessive_duplicate_self_citation': True,
                            }
                            excessive_self_cite_alerts.append(alert_rec)
                            shared_citation_records.append(alert_rec)
                            add_diff(
                                'shared_citation',
                                'true_conflict',
                                pa, pb,
                                ha['locator'], hb['locator'],
                                ha['matched'], hb['matched'],
                                ha['excerpt'], hb['excerpt'],
                                f'两稿均使用显式自引表述（"{ha["matched"]}" / "{hb["matched"]}"）支撑高度重叠的同一主张（重合度 {sim:.2f}）。',
                                '请评估两稿自引主张是否存在冗余重复，必要时改由独立第三方证据支撑。',
                                severity_override='medium',
                            )
                            break

    by_classification = {c: 0 for c in VALID_DIFFERENCE_CLASSIFICATIONS}
    by_dimension: dict[str, int] = {}
    for d in differences:
        by_classification[d['difference_classification']] += 1
        by_dimension[d['dimension']] = by_dimension.get(d['dimension'], 0) + 1

    # Strip non-serializable token sets before returning profiles
    clean_profiles = []
    for prof in profiles:
        clean_profiles.append({
            'id': prof['id'],
            'title': prof['title'],
            'version_label': prof['version_label'],
            'phase_tags': prof['phase_tags'],
            'cohort_tags': prof['cohort_tags'],
            'population_tags': prof['population_tags'],
            'sample_size_count': len(prof['sample_sizes']),
            'headline_result_count': len(prof['results']),
            'methods': prof['methods'],
            'data_sources': prof['data_sources'],
            'citation_count': len(prof['citations']),
        })

    return {
        'schema': SCHEMA,
        'project_id': pid,
        'llm_called': False,
        'network_called': False,
        'manuscript_count': len(clean_profiles),
        'manuscripts': clean_profiles,
        'differences': differences,
        'shared_citations': {
            'total_shared': len(shared_citation_records),
            'excessive_self_citation_count': len(excessive_self_cite_alerts),
            'items': shared_citation_records,
            'excessive_alerts': excessive_self_cite_alerts,
        },
        'summary': {
            'total_differences': len(differences),
            'true_conflict_count': by_classification['true_conflict'],
            'different_study_phase_count': by_classification['different_study_phase'],
            'different_cohort_or_sample_count': by_classification['different_cohort_or_sample'],
            'different_statistical_definition_count': by_classification['different_statistical_definition'],
            'excessive_self_citation_alerts': len(excessive_self_cite_alerts),
            'by_classification': by_classification,
            'by_dimension': by_dimension,
        },
        'isolation_verified': True,
        'honesty_notice': HONESTY_NOTICE,
    }
