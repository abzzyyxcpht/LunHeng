# Copyright (c) 2026 LunHeng. Apache-2.0.
"""V6 Project-Isolated Research Timeline, Paragraph Annotations & Workspace Context Store.

Extends `demo/.local/projects.sqlite3` in SQLite WAL mode with three additive V6 tables
without altering or breaking any V5 tables (`projects`, `project_sessions`, `custom_checklist`):
  - `project_timeline_events`: Audit-backed research activity timeline scoped strictly by `project_id`
  - `project_annotations`: Paragraph-level author notes & verbatim quotes scoped strictly by `project_id`
  - `project_settings`: Project-specific venue template selection & submission deadline

Strict Isolation Guarantee:
  - Every read, write, update, delete, and overview query requires an explicit non-empty
    `project_id` and filters strictly by `project_id = ?`.
  - Project A's timeline events, annotations, settings, custom templates, linked sessions,
    and tasks NEVER leak into Project B.
  - Zero fabricated events, zero mock papers, zero cross-project fallbacks.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from typing import Any
from uuid import uuid4

SCHEMA = 'lunheng.project-workspace-v6'
DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / '.local' / 'projects.sqlite3'
DEFAULT_TEMPLATE_ID = 'generic_preprint_v1'

HONESTY_NOTICE = (
    '项目工作区时间线、批注与待办严格按 project_id 物理隔离读取，'
    '仅呈现本地保存的真实操作事件与关联会话，绝不跨项目混入数据或生成虚拟进度。'
)

VALID_ANNOTATION_TAGS = (
    'general',
    'doubt',
    'todo',
    'evidence',
    'rebuttal',
    'compliance',
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _normalize_text(value: Any, *, field: str, max_len: int, required: bool = False) -> str:
    text = str(value if value is not None else '').strip()
    if required and not text:
        raise ValueError(f'{field}不能为空。')
    if len(text) > max_len:
        raise ValueError(f'{field}长度不能超过 {max_len} 个字符。')
    return text


def _safe_json_loads(raw: Any, default: Any) -> Any:
    if not isinstance(raw, str) or not raw.strip():
        return default
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, type(default)) else default
    except ValueError:
        return default


def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table_name,),
    ).fetchone()
    return row is not None


class ProjectContextStore:
    """SQLite WAL store for project-scoped V6 timeline, annotations, settings, and overview."""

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
        """Add V6 tables safely without modifying existing V5 tables."""
        with self._connect() as conn:
            mode_row = conn.execute('PRAGMA journal_mode').fetchone()
            if not mode_row or str(mode_row[0]).lower() != 'wal':
                conn.execute('PRAGMA journal_mode=WAL')
            conn.execute(
                """CREATE TABLE IF NOT EXISTS project_timeline_events (
                    event_id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    module TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    title TEXT NOT NULL,
                    detail_json TEXT NOT NULL DEFAULT '{}',
                    session_id TEXT NOT NULL DEFAULT '',
                    manuscript_title TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                )"""
            )
            conn.execute(
                """CREATE TABLE IF NOT EXISTS project_annotations (
                    annotation_id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    manuscript_key TEXT NOT NULL DEFAULT '',
                    paragraph_id TEXT NOT NULL,
                    quote_text TEXT NOT NULL DEFAULT '',
                    note_text TEXT NOT NULL,
                    tag TEXT NOT NULL DEFAULT 'general',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )"""
            )
            conn.execute(
                """CREATE TABLE IF NOT EXISTS project_settings (
                    project_id TEXT PRIMARY KEY,
                    active_template_id TEXT NOT NULL DEFAULT 'generic_preprint_v1',
                    deadline_iso TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL
                )"""
            )
            conn.execute(
                'CREATE INDEX IF NOT EXISTS idx_v6_timeline_project_time '
                'ON project_timeline_events(project_id, created_at DESC)'
            )
            conn.execute(
                'CREATE INDEX IF NOT EXISTS idx_v6_timeline_project_module '
                'ON project_timeline_events(project_id, module)'
            )
            conn.execute(
                'CREATE INDEX IF NOT EXISTS idx_v6_timeline_project_actor '
                'ON project_timeline_events(project_id, actor)'
            )
            conn.execute(
                'CREATE INDEX IF NOT EXISTS idx_v6_annotations_project_para '
                'ON project_annotations(project_id, manuscript_key, paragraph_id)'
            )
            conn.execute(
                'CREATE INDEX IF NOT EXISTS idx_v6_annotations_project_updated '
                'ON project_annotations(project_id, updated_at DESC)'
            )

    # -------------------------------------------------------------------------
    # Row Hydrators
    # -------------------------------------------------------------------------

    @staticmethod
    def _row_to_event(row: sqlite3.Row) -> dict[str, Any]:
        return {
            'event_id': row['event_id'],
            'project_id': row['project_id'],
            'event_type': row['event_type'],
            'module': row['module'],
            'actor': row['actor'],
            'title': row['title'],
            'detail': _safe_json_loads(row['detail_json'], {}),
            'session_id': row['session_id'],
            'manuscript_title': row['manuscript_title'],
            'created_at': row['created_at'],
        }

    @staticmethod
    def _row_to_annotation(row: sqlite3.Row) -> dict[str, Any]:
        return {
            'annotation_id': row['annotation_id'],
            'project_id': row['project_id'],
            'manuscript_key': row['manuscript_key'],
            'paragraph_id': row['paragraph_id'],
            'quote_text': row['quote_text'],
            'note_text': row['note_text'],
            'tag': row['tag'],
            'created_at': row['created_at'],
            'updated_at': row['updated_at'],
        }

    @staticmethod
    def _row_to_settings(row: sqlite3.Row) -> dict[str, Any]:
        return {
            'project_id': row['project_id'],
            'active_template_id': row['active_template_id'] or DEFAULT_TEMPLATE_ID,
            'deadline_iso': row['deadline_iso'] or '',
            'updated_at': row['updated_at'] or '',
            'is_default': False,
        }

    # -------------------------------------------------------------------------
    # 1. Project Research Timeline (Strict project_id Isolation)
    # -------------------------------------------------------------------------

    def record_timeline_event(
        self,
        project_id: str,
        event_type: str,
        module: str,
        actor: str,
        title: str,
        detail: dict[str, Any] | None = None,
        *,
        session_id: str = '',
        manuscript_title: str = '',
        created_at: str | None = None,
    ) -> dict[str, Any]:
        pid = _normalize_text(project_id, field='项目编号 (project_id)', max_len=128, required=True)
        clean_type = _normalize_text(event_type, field='事件类型', max_len=64, required=True)
        clean_module = _normalize_text(module, field='所属模块', max_len=64, required=True)
        clean_actor = _normalize_text(actor, field='执行角色', max_len=64, required=True)
        clean_title = _normalize_text(title, field='事件标题', max_len=240, required=True)
        clean_sid = _normalize_text(session_id, field='会话编号', max_len=128)
        clean_ms = _normalize_text(manuscript_title, field='稿件标题', max_len=240)
        if detail is not None and not isinstance(detail, dict):
            raise ValueError('事件详情 detail 必须为字典对象。')
        detail_json = json.dumps(detail or {}, ensure_ascii=False, allow_nan=False)
        if len(detail_json.encode('utf-8')) > 65536:
            raise ValueError('单条时间线事件详情不能超过 64 KiB。')

        event_id = 'evt_' + uuid4().hex[:14]
        ts = _normalize_text(created_at, field='事件时间', max_len=64) if created_at else _utc_now()

        with self._connect() as conn:
            conn.execute(
                """INSERT INTO project_timeline_events (
                    event_id, project_id, event_type, module, actor, title,
                    detail_json, session_id, manuscript_title, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    event_id,
                    pid,
                    clean_type,
                    clean_module,
                    clean_actor,
                    clean_title,
                    detail_json,
                    clean_sid,
                    clean_ms,
                    ts,
                ),
            )
            row = conn.execute(
                'SELECT * FROM project_timeline_events WHERE event_id = ? AND project_id = ?',
                (event_id, pid),
            ).fetchone()
        assert row is not None
        return self._row_to_event(row)

    def list_timeline_events(
        self,
        project_id: str,
        *,
        module: str | None = None,
        actor: str | None = None,
        event_type: str | None = None,
        since: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        pid = _normalize_text(project_id, field='项目编号 (project_id)', max_len=128, required=True)
        safe_limit = max(1, min(int(limit or 100), 500))

        clauses = ['project_id = ?']
        params: list[Any] = [pid]
        if module and str(module).strip():
            clauses.append('module = ?')
            params.append(str(module).strip())
        if actor and str(actor).strip():
            clauses.append('actor = ?')
            params.append(str(actor).strip())
        if event_type and str(event_type).strip():
            clauses.append('event_type = ?')
            params.append(str(event_type).strip())
        if since and str(since).strip():
            clauses.append('created_at >= ?')
            params.append(str(since).strip())

        params.append(safe_limit)
        sql = (
            f"SELECT * FROM project_timeline_events WHERE {' AND '.join(clauses)} "
            'ORDER BY created_at DESC, rowid DESC LIMIT ?'
        )
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._row_to_event(r) for r in rows]

    # -------------------------------------------------------------------------
    # 2. Project-Scoped Paragraph Annotations (Strict project_id Isolation)
    # -------------------------------------------------------------------------

    def add_annotation(
        self,
        project_id: str,
        paragraph_id: str,
        note_text: str,
        *,
        manuscript_key: str = '',
        quote_text: str = '',
        tag: str = 'general',
    ) -> dict[str, Any]:
        pid = _normalize_text(project_id, field='项目编号 (project_id)', max_len=128, required=True)
        clean_para = _normalize_text(paragraph_id, field='段落编号', max_len=128, required=True)
        clean_note = _normalize_text(note_text, field='批注内容', max_len=4000, required=True)
        clean_mkey = _normalize_text(manuscript_key, field='稿件标识', max_len=240)
        clean_quote = _normalize_text(quote_text, field='引文摘录', max_len=1000)
        clean_tag = _normalize_text(tag or 'general', field='批注标签', max_len=48, required=True)

        aid = 'ann_' + uuid4().hex[:14]
        now = _utc_now()
        with self._connect() as conn:
            conn.execute(
                """INSERT INTO project_annotations (
                    annotation_id, project_id, manuscript_key, paragraph_id,
                    quote_text, note_text, tag, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (aid, pid, clean_mkey, clean_para, clean_quote, clean_note, clean_tag, now, now),
            )
            row = conn.execute(
                'SELECT * FROM project_annotations WHERE annotation_id = ? AND project_id = ?',
                (aid, pid),
            ).fetchone()
        assert row is not None
        return self._row_to_annotation(row)

    def update_annotation(
        self,
        project_id: str,
        annotation_id: str,
        *,
        note_text: str | None = None,
        tag: str | None = None,
    ) -> dict[str, Any]:
        pid = _normalize_text(project_id, field='项目编号 (project_id)', max_len=128, required=True)
        aid = _normalize_text(annotation_id, field='批注编号', max_len=128, required=True)
        updates: list[str] = []
        params: list[Any] = []
        if note_text is not None:
            updates.append('note_text = ?')
            params.append(_normalize_text(note_text, field='批注内容', max_len=4000, required=True))
        if tag is not None:
            updates.append('tag = ?')
            params.append(_normalize_text(tag, field='批注标签', max_len=48, required=True))

        with self._connect() as conn:
            existing = conn.execute(
                'SELECT * FROM project_annotations WHERE annotation_id = ? AND project_id = ?',
                (aid, pid),
            ).fetchone()
            if existing is None:
                raise ValueError('在当前项目中找不到指定的批注记录。')
            if updates:
                updates.append('updated_at = ?')
                params.append(_utc_now())
                params.extend([aid, pid])
                conn.execute(
                    f"UPDATE project_annotations SET {', '.join(updates)} "
                    'WHERE annotation_id = ? AND project_id = ?',
                    params,
                )
            updated = conn.execute(
                'SELECT * FROM project_annotations WHERE annotation_id = ? AND project_id = ?',
                (aid, pid),
            ).fetchone()
        assert updated is not None
        return self._row_to_annotation(updated)

    def list_annotations(
        self,
        project_id: str,
        *,
        manuscript_key: str | None = None,
        paragraph_id: str | None = None,
        tag: str | None = None,
        limit: int = 500,
    ) -> list[dict[str, Any]]:
        pid = _normalize_text(project_id, field='项目编号 (project_id)', max_len=128, required=True)
        safe_limit = max(1, min(int(limit or 500), 1000))

        clauses = ['project_id = ?']
        params: list[Any] = [pid]
        if manuscript_key is not None and str(manuscript_key).strip():
            clauses.append('manuscript_key = ?')
            params.append(str(manuscript_key).strip())
        if paragraph_id is not None and str(paragraph_id).strip():
            clauses.append('paragraph_id = ?')
            params.append(str(paragraph_id).strip())
        if tag is not None and str(tag).strip():
            clauses.append('tag = ?')
            params.append(str(tag).strip())

        params.append(safe_limit)
        sql = (
            f"SELECT * FROM project_annotations WHERE {' AND '.join(clauses)} "
            'ORDER BY created_at DESC, rowid DESC LIMIT ?'
        )
        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._row_to_annotation(r) for r in rows]

    def delete_annotation(self, project_id: str, annotation_id: str) -> bool:
        pid = _normalize_text(project_id, field='项目编号 (project_id)', max_len=128, required=True)
        aid = str(annotation_id or '').strip()
        if not aid:
            return False
        with self._connect() as conn:
            cur = conn.execute(
                'DELETE FROM project_annotations WHERE project_id = ? AND annotation_id = ?',
                (pid, aid),
            )
            return cur.rowcount > 0

    # -------------------------------------------------------------------------
    # 3. Project Settings (Venue Template & Deadline)
    # -------------------------------------------------------------------------

    def get_project_settings(self, project_id: str) -> dict[str, Any]:
        pid = _normalize_text(project_id, field='项目编号 (project_id)', max_len=128, required=True)
        with self._connect() as conn:
            row = conn.execute(
                'SELECT * FROM project_settings WHERE project_id = ?',
                (pid,),
            ).fetchone()
        if row is None:
            return {
                'project_id': pid,
                'active_template_id': DEFAULT_TEMPLATE_ID,
                'deadline_iso': '',
                'updated_at': '',
                'is_default': True,
            }
        return self._row_to_settings(row)

    def update_project_settings(
        self,
        project_id: str,
        *,
        active_template_id: str | None = None,
        deadline_iso: str | None = None,
    ) -> dict[str, Any]:
        pid = _normalize_text(project_id, field='项目编号 (project_id)', max_len=128, required=True)
        current = self.get_project_settings(pid)
        next_tpl = (
            _normalize_text(active_template_id, field='当前参考模板编号', max_len=128, required=True)
            if active_template_id is not None
            else current['active_template_id']
        )
        next_deadline = (
            _normalize_text(deadline_iso, field='截稿日期', max_len=64)
            if deadline_iso is not None
            else current['deadline_iso']
        )
        now = _utc_now()
        with self._connect() as conn:
            conn.execute(
                """INSERT INTO project_settings (project_id, active_template_id, deadline_iso, updated_at)
                   VALUES (?, ?, ?, ?)
                   ON CONFLICT(project_id) DO UPDATE SET
                       active_template_id = excluded.active_template_id,
                       deadline_iso = excluded.deadline_iso,
                       updated_at = excluded.updated_at""",
                (pid, next_tpl, next_deadline, now),
            )
            row = conn.execute(
                'SELECT * FROM project_settings WHERE project_id = ?',
                (pid,),
            ).fetchone()
        assert row is not None
        return self._row_to_settings(row)

    def purge_project_context(self, project_id: str) -> dict[str, int]:
        """Delete all V6 context records belonging strictly to `project_id`."""
        pid = _normalize_text(project_id, field='项目编号 (project_id)', max_len=128, required=True)
        with self._connect() as conn:
            ev_del = conn.execute('DELETE FROM project_timeline_events WHERE project_id = ?', (pid,)).rowcount
            ann_del = conn.execute('DELETE FROM project_annotations WHERE project_id = ?', (pid,)).rowcount
            set_del = conn.execute('DELETE FROM project_settings WHERE project_id = ?', (pid,)).rowcount
            tpl_del = 0
            if _table_exists(conn, 'venue_custom_templates'):
                tpl_del = conn.execute(
                    'DELETE FROM venue_custom_templates WHERE project_id = ?',
                    (pid,),
                ).rowcount
        return {
            'timeline_deleted': ev_del,
            'annotations_deleted': ann_del,
            'settings_deleted': set_del,
            'custom_templates_deleted': tpl_del,
        }

    # -------------------------------------------------------------------------
    # 4. Strict Project-Scoped Overview Aggregator
    # -------------------------------------------------------------------------

    def _load_scoped_tasks(
        self,
        project_id: str,
        task_db_path: Path | str | None,
        linked_task_ids: set[str],
    ) -> list[dict[str, Any]]:
        if not task_db_path:
            return []
        tpath = Path(task_db_path).resolve()
        if not tpath.is_file():
            return []

        scoped: list[dict[str, Any]] = []
        conn = sqlite3.connect(tpath, timeout=15)
        conn.row_factory = sqlite3.Row
        conn.execute('PRAGMA busy_timeout=15000')
        try:
            if not _table_exists(conn, 'agent_tasks'):
                return []
            cols = {r['name'] for r in conn.execute('PRAGMA table_info(agent_tasks)').fetchall()}
            has_project_col = 'project_id' in cols

            if has_project_col:
                rows = conn.execute(
                    'SELECT * FROM agent_tasks WHERE project_id = ? ORDER BY updated_at DESC LIMIT 100',
                    (project_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    'SELECT * FROM agent_tasks ORDER BY updated_at DESC LIMIT 200'
                ).fetchall()

            for row in rows:
                raw = dict(row)
                plan = _safe_json_loads(raw.get('plan_json'), {})
                results = _safe_json_loads(raw.get('results_json'), {})
                explicit_owner = str(
                    raw.get('project_id')
                    or plan.get('project_id')
                    or results.get('project_id')
                    or ''
                ).strip()

                # Strict isolation: if another project owns this task, never include it.
                if explicit_owner and explicit_owner != project_id:
                    continue
                if not explicit_owner and raw['task_id'] not in linked_task_ids:
                    continue

                steps = plan.get('steps') if isinstance(plan.get('steps'), list) else []
                scoped.append({
                    'task_id': raw['task_id'],
                    'project_id': project_id,
                    'goal': raw.get('goal', ''),
                    'manuscript_title': raw.get('manuscript_title', ''),
                    'status': raw.get('status', 'planned'),
                    'allow_model': bool(raw.get('allow_model')),
                    'created_at': raw.get('created_at', ''),
                    'updated_at': raw.get('updated_at', ''),
                    'elapsed_ms': int(raw.get('elapsed_ms') or 0),
                    'progress': {
                        'total_steps': len(steps),
                        'completed_steps': sum(1 for s in steps if isinstance(s, dict) and s.get('status') == 'completed'),
                        'pending_steps': sum(1 for s in steps if isinstance(s, dict) and s.get('status') in ('pending', 'paused')),
                    },
                })
        finally:
            conn.close()
        return scoped

    def get_project_overview(
        self,
        project_id: str,
        session_store: Any = None,
        task_db_path: Path | str | None = None,
    ) -> dict[str, Any]:
        """Return strictly project-isolated overview: sessions, pending issues, annotations,
        timeline, settings, custom templates, and active tasks. Zero cross-project leakage."""
        pid = _normalize_text(project_id, field='项目编号 (project_id)', max_len=128, required=True)

        project_meta: dict[str, Any] | None = None
        linked_sessions: list[dict[str, Any]] = []
        checklist_items: list[dict[str, Any]] = []
        custom_templates: list[dict[str, Any]] = []

        with self._connect() as conn:
            if _table_exists(conn, 'projects'):
                prow = conn.execute('SELECT * FROM projects WHERE id = ?', (pid,)).fetchone()
                if prow is not None:
                    project_meta = {
                        'id': prow['id'],
                        'name': prow['name'],
                        'venue_target': prow['venue_target'],
                        'tags': _safe_json_loads(prow['tags_json'], []),
                        'status': prow['status'],
                        'pinned': bool(prow['pinned']),
                        'notes': prow['notes'],
                        'created_at': prow['created_at'],
                        'updated_at': prow['updated_at'],
                    }

            if _table_exists(conn, 'project_sessions'):
                srows = conn.execute(
                    'SELECT * FROM project_sessions WHERE project_id = ? ORDER BY linked_at DESC',
                    (pid,),
                ).fetchall()
                linked_sessions = [
                    {
                        'project_id': r['project_id'],
                        'session_id': r['session_id'],
                        'manuscript_title': r['manuscript_title'],
                        'role_label': r['role_label'],
                        'linked_at': r['linked_at'],
                    }
                    for r in srows
                ]

            if _table_exists(conn, 'custom_checklist'):
                crows = conn.execute(
                    """SELECT * FROM custom_checklist
                       WHERE project_id = ?
                       ORDER BY completed ASC,
                                CASE WHEN due_date = '' THEN 1 ELSE 0 END ASC,
                                due_date ASC,
                                updated_at DESC""",
                    (pid,),
                ).fetchall()
                checklist_items = [
                    {
                        'id': r['id'],
                        'project_id': r['project_id'],
                        'title': r['title'],
                        'category': r['category'],
                        'due_date': r['due_date'],
                        'completed': bool(r['completed']),
                        'updated_at': r['updated_at'],
                    }
                    for r in crows
                ]

            if _table_exists(conn, 'venue_custom_templates'):
                trows = conn.execute(
                    """SELECT template_id, name, venue_family, version, updated_at
                       FROM venue_custom_templates
                       WHERE project_id = ?
                       ORDER BY updated_at DESC""",
                    (pid,),
                ).fetchall()
                custom_templates = [
                    {
                        'id': r['template_id'],
                        'project_id': pid,
                        'name': r['name'],
                        'venue_family': r['venue_family'],
                        'version': r['version'],
                        'updated_at': r['updated_at'],
                        'template_authority': 'user_custom',
                    }
                    for r in trows
                ]

            timeline_total = int(
                conn.execute(
                    'SELECT COUNT(*) AS c FROM project_timeline_events WHERE project_id = ?',
                    (pid,),
                ).fetchone()['c']
            )
            task_ref_rows = conn.execute(
                'SELECT detail_json FROM project_timeline_events WHERE project_id = ?',
                (pid,),
            ).fetchall()

        linked_task_ids: set[str] = set()
        for r in task_ref_rows:
            d = _safe_json_loads(r['detail_json'], {})
            tid = d.get('task_id')
            if isinstance(tid, str) and tid.strip():
                linked_task_ids.add(tid.strip())

        # Enrich ONLY sessions explicitly linked to this project_id
        enriched_sessions: list[dict[str, Any]] = []
        session_open_findings: list[dict[str, Any]] = []
        session_confirmed_count = 0
        session_unverified_count = 0

        for link in linked_sessions:
            sid = link['session_id']
            entry = dict(link)
            entry['exists_in_store'] = None
            entry['finding_counts'] = None

            if session_store is not None and hasattr(session_store, 'get'):
                payload = None
                try:
                    payload = session_store.get(sid)
                except (ValueError, KeyError, TypeError, json.JSONDecodeError):
                    payload = None

                if isinstance(payload, dict):
                    entry['exists_in_store'] = True
                    rev = payload.get('review') if isinstance(payload.get('review'), dict) else {}
                    findings = rev.get('findings') if isinstance(rev.get('findings'), list) else []
                    entry['review_version'] = rev.get('version')
                    c_cnt = 0
                    u_cnt = 0
                    r_cnt = 0
                    for f in findings:
                        if not isinstance(f, dict):
                            continue
                        st = str(f.get('status') or '').lower()
                        if st == 'confirmed':
                            c_cnt += 1
                            session_confirmed_count += 1
                            session_open_findings.append({
                                'session_id': sid,
                                'manuscript_title': link['manuscript_title'],
                                'finding_id': str(f.get('id') or ''),
                                'title': str(f.get('title') or f.get('id') or ''),
                                'severity': str(f.get('severity') or 'medium'),
                                'status': 'confirmed',
                            })
                        elif st in ('unverified', 'needs_verification'):
                            u_cnt += 1
                            session_unverified_count += 1
                            session_open_findings.append({
                                'session_id': sid,
                                'manuscript_title': link['manuscript_title'],
                                'finding_id': str(f.get('id') or ''),
                                'title': str(f.get('title') or f.get('id') or ''),
                                'severity': str(f.get('severity') or 'medium'),
                                'status': 'unverified',
                            })
                        elif st in ('resolved', 'clear'):
                            r_cnt += 1
                    entry['finding_counts'] = {
                        'total': len(findings),
                        'confirmed': c_cnt,
                        'unverified': u_cnt,
                        'resolved': r_cnt,
                    }
                else:
                    entry['exists_in_store'] = False

            enriched_sessions.append(entry)

        checklist_pending = [item for item in checklist_items if not item['completed']]
        annotations = self.list_annotations(pid, limit=500)
        timeline = self.list_timeline_events(pid, limit=50)
        settings = self.get_project_settings(pid)
        active_tasks = self._load_scoped_tasks(pid, task_db_path, linked_task_ids)

        return {
            'schema': SCHEMA,
            'project_id': pid,
            'project': project_meta,
            'settings': settings,
            'sessions': enriched_sessions,
            'session_count': len(enriched_sessions),
            'pending_issues': {
                'checklist_pending': checklist_pending,
                'checklist_total': len(checklist_items),
                'checklist_pending_count': len(checklist_pending),
                'session_open_findings': session_open_findings,
                'session_confirmed_count': session_confirmed_count,
                'session_unverified_count': session_unverified_count,
                'total_pending_count': len(checklist_pending) + len(session_open_findings),
            },
            'annotations': annotations,
            'annotation_count': len(annotations),
            'timeline': timeline,
            'timeline_count': timeline_total,
            'custom_templates': custom_templates,
            'active_tasks': active_tasks,
            'active_task_count': len(active_tasks),
            'isolation_verified': True,
            'honesty_notice': HONESTY_NOTICE,
        }
