# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Persistent SQLite WAL multi-project workspace store for LunHeng (论衡).

Organizes real saved audit sessions and author-maintained submission checklists
into named research project workspaces (e.g., per target journal/conference).
Never invents fake papers or synthetic progress metrics: when initialized on an
empty database, first read seeds a single clean default workspace ("默认科研项目")
with an empty session list.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from typing import Any
from uuid import uuid4

SCHEMA = 'lunheng.projects.v1'
VALID_STATUSES = ('active', 'archived')
DEFAULT_PROJECT_NAME = '默认科研项目'
DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / '.local' / 'projects.sqlite3'
HONESTY_NOTICE = '项目空间仅汇总本地保存的真实会话关联与自建任务，不会自动生成示例论文或虚拟进度。'


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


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
        raw = [part.strip() for part in tags.replace('，', ',').split(',')]
    elif isinstance(tags, (list, tuple)):
        raw = [str(item or '').strip() for item in tags]
    else:
        raise ValueError('项目标签必须为字符串数组或逗号分隔字符串。')
    seen: set[str] = set()
    cleaned: list[str] = []
    for item in raw:
        if not item:
            continue
        if len(item) > 40:
            raise ValueError('单个项目标签长度不能超过 40 个字符。')
        key = item.lower()
        if key in seen:
            continue
        seen.add(key)
        cleaned.append(item)
        if len(cleaned) > 20:
            raise ValueError('单个项目的标签数量不能超过 20 个。')
    return cleaned


class ProjectWorkspaceStore:
    """SQLite WAL store for multi-project research workspaces, session links, and checklists."""

    def __init__(self, db_path: Path | str | None = None):
        self.path = Path(db_path or DEFAULT_DB_PATH).resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute('PRAGMA foreign_keys = ON')
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute('PRAGMA journal_mode=WAL')
            conn.execute(
                """CREATE TABLE IF NOT EXISTS workspace_meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )"""
            )
            conn.execute(
                """CREATE TABLE IF NOT EXISTS projects (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    venue_target TEXT NOT NULL DEFAULT '',
                    tags_json TEXT NOT NULL DEFAULT '[]',
                    status TEXT NOT NULL DEFAULT 'active',
                    pinned INTEGER NOT NULL DEFAULT 0,
                    notes TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )"""
            )
            conn.execute(
                """CREATE TABLE IF NOT EXISTS project_sessions (
                    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                    session_id TEXT NOT NULL,
                    manuscript_title TEXT NOT NULL DEFAULT '',
                    role_label TEXT NOT NULL DEFAULT 'primary',
                    linked_at TEXT NOT NULL,
                    PRIMARY KEY (project_id, session_id)
                )"""
            )
            conn.execute(
                """CREATE TABLE IF NOT EXISTS custom_checklist (
                    id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                    title TEXT NOT NULL,
                    category TEXT NOT NULL DEFAULT 'general',
                    due_date TEXT NOT NULL DEFAULT '',
                    completed INTEGER NOT NULL DEFAULT 0,
                    updated_at TEXT NOT NULL
                )"""
            )
            conn.execute(
                'CREATE INDEX IF NOT EXISTS idx_project_sessions_session ON project_sessions(session_id)'
            )
            conn.execute(
                'CREATE INDEX IF NOT EXISTS idx_custom_checklist_project ON custom_checklist(project_id)'
            )

    def _ensure_default_workspace(self, conn: sqlite3.Connection) -> None:
        """Seed one clean default workspace ONLY if the store is empty on first read."""
        meta = conn.execute(
            "SELECT value FROM workspace_meta WHERE key = 'default_seeded'"
        ).fetchone()
        if meta is not None:
            return
        count = conn.execute('SELECT COUNT(*) AS c FROM projects').fetchone()['c']
        if count == 0:
            now = _utc_now()
            conn.execute(
                """INSERT INTO projects
                   (id, name, venue_target, tags_json, status, pinned, notes, created_at, updated_at)
                   VALUES (?, ?, '', '[]', 'active', 0, '', ?, ?)""",
                ('prj_' + uuid4().hex[:12], DEFAULT_PROJECT_NAME, now, now),
            )
        conn.execute(
            "INSERT OR REPLACE INTO workspace_meta (key, value) VALUES ('default_seeded', '1')"
        )

    @staticmethod
    def _row_to_checklist_item(row: sqlite3.Row) -> dict[str, Any]:
        return {
            'id': row['id'],
            'project_id': row['project_id'],
            'title': row['title'],
            'category': row['category'],
            'due_date': row['due_date'],
            'completed': bool(row['completed']),
            'updated_at': row['updated_at'],
        }

    @staticmethod
    def _row_to_session_link(row: sqlite3.Row) -> dict[str, Any]:
        return {
            'project_id': row['project_id'],
            'session_id': row['session_id'],
            'manuscript_title': row['manuscript_title'],
            'role_label': row['role_label'],
            'linked_at': row['linked_at'],
        }

    def _hydrate_project(
        self,
        row: sqlite3.Row,
        links_by_project: dict[str, list[dict[str, Any]]],
        checklist_by_project: dict[str, list[dict[str, Any]]],
    ) -> dict[str, Any]:
        try:
            tags = json.loads(row['tags_json'] or '[]')
            if not isinstance(tags, list):
                tags = []
        except ValueError:
            tags = []
        links = links_by_project.get(row['id'], [])
        checklist = checklist_by_project.get(row['id'], [])
        completed_count = sum(1 for item in checklist if item['completed'])
        return {
            'id': row['id'],
            'name': row['name'],
            'venue_target': row['venue_target'],
            'tags': tags,
            'status': row['status'],
            'pinned': bool(row['pinned']),
            'notes': row['notes'],
            'created_at': row['created_at'],
            'updated_at': row['updated_at'],
            'linked_sessions': links,
            'session_count': len(links),
            'checklist': checklist,
            'checklist_summary': {
                'total': len(checklist),
                'completed': completed_count,
                'pending': len(checklist) - completed_count,
            },
        }

    def _fetch_projects(
        self,
        conn: sqlite3.Connection,
        *,
        include_archived: bool,
    ) -> list[dict[str, Any]]:
        if include_archived:
            rows = conn.execute(
                """SELECT * FROM projects
                   ORDER BY CASE status WHEN 'active' THEN 0 ELSE 1 END,
                            pinned DESC, updated_at DESC, created_at DESC"""
            ).fetchall()
        else:
            rows = conn.execute(
                """SELECT * FROM projects
                   WHERE status = 'active'
                   ORDER BY pinned DESC, updated_at DESC, created_at DESC"""
            ).fetchall()
        if not rows:
            return []
        project_ids = [r['id'] for r in rows]
        placeholders = ','.join('?' for _ in project_ids)
        link_rows = conn.execute(
            f"""SELECT * FROM project_sessions
                WHERE project_id IN ({placeholders})
                ORDER BY linked_at DESC""",
            project_ids,
        ).fetchall()
        checklist_rows = conn.execute(
            f"""SELECT * FROM custom_checklist
                WHERE project_id IN ({placeholders})
                ORDER BY completed ASC,
                         CASE WHEN due_date = '' THEN 1 ELSE 0 END ASC,
                         due_date ASC,
                         updated_at DESC""",
            project_ids,
        ).fetchall()

        links_by_project: dict[str, list[dict[str, Any]]] = {}
        for lr in link_rows:
            links_by_project.setdefault(lr['project_id'], []).append(
                self._row_to_session_link(lr)
            )
        checklist_by_project: dict[str, list[dict[str, Any]]] = {}
        for cr in checklist_rows:
            checklist_by_project.setdefault(cr['project_id'], []).append(
                self._row_to_checklist_item(cr)
            )
        return [
            self._hydrate_project(r, links_by_project, checklist_by_project)
            for r in rows
        ]

    def _fetch_one_project(self, conn: sqlite3.Connection, project_id: str) -> dict[str, Any] | None:
        row = conn.execute('SELECT * FROM projects WHERE id = ?', (project_id,)).fetchone()
        if row is None:
            return None
        link_rows = conn.execute(
            'SELECT * FROM project_sessions WHERE project_id = ? ORDER BY linked_at DESC',
            (project_id,),
        ).fetchall()
        checklist_rows = conn.execute(
            """SELECT * FROM custom_checklist
               WHERE project_id = ?
               ORDER BY completed ASC,
                        CASE WHEN due_date = '' THEN 1 ELSE 0 END ASC,
                        due_date ASC,
                        updated_at DESC""",
            (project_id,),
        ).fetchall()
        return self._hydrate_project(
            row,
            {project_id: [self._row_to_session_link(r) for r in link_rows]},
            {project_id: [self._row_to_checklist_item(r) for r in checklist_rows]},
        )

    def list_projects(self, include_archived: bool = False) -> list[dict[str, Any]]:
        with self._connect() as conn:
            self._ensure_default_workspace(conn)
            return self._fetch_projects(conn, include_archived=bool(include_archived))

    def get_project(self, project_id: str) -> dict[str, Any] | None:
        pid = str(project_id or '').strip()
        if not pid:
            return None
        with self._connect() as conn:
            return self._fetch_one_project(conn, pid)

    def create_project(
        self,
        name: str,
        venue_target: str = '',
        tags: list[str] | str | None = None,
        notes: str = '',
        *,
        pinned: bool = False,
    ) -> dict[str, Any]:
        clean_name = _normalize_text(name, field='项目名称', max_len=120, required=True)
        clean_venue = _normalize_text(venue_target, field='目标期刊/会议', max_len=120)
        clean_tags = _normalize_tags(tags)
        clean_notes = _normalize_text(notes, field='项目备注', max_len=4000)
        if not isinstance(pinned, bool):
            raise ValueError('pinned 必须为布尔值。')

        project_id = 'prj_' + uuid4().hex[:12]
        now = _utc_now()
        with self._connect() as conn:
            conn.execute(
                """INSERT INTO projects
                   (id, name, venue_target, tags_json, status, pinned, notes, created_at, updated_at)
                   VALUES (?, ?, ?, ?, 'active', ?, ?, ?, ?)""",
                (
                    project_id,
                    clean_name,
                    clean_venue,
                    json.dumps(clean_tags, ensure_ascii=False),
                    1 if pinned else 0,
                    clean_notes,
                    now,
                    now,
                ),
            )
            conn.execute(
                "INSERT OR REPLACE INTO workspace_meta (key, value) VALUES ('default_seeded', '1')"
            )
            created = self._fetch_one_project(conn, project_id)
        assert created is not None
        return created

    def update_project(self, project_id: str, **fields: Any) -> dict[str, Any]:
        pid = _normalize_text(project_id, field='项目编号', max_len=128, required=True)
        allowed = {'name', 'venue_target', 'tags', 'status', 'pinned', 'notes'}
        unknown = set(fields) - allowed
        if unknown:
            raise ValueError('包含未识别的项目更新字段：' + ', '.join(sorted(unknown)))

        updates: list[str] = []
        params: list[Any] = []
        if 'name' in fields and fields['name'] is not None:
            updates.append('name = ?')
            params.append(_normalize_text(fields['name'], field='项目名称', max_len=120, required=True))
        if 'venue_target' in fields and fields['venue_target'] is not None:
            updates.append('venue_target = ?')
            params.append(_normalize_text(fields['venue_target'], field='目标期刊/会议', max_len=120))
        if 'tags' in fields and fields['tags'] is not None:
            updates.append('tags_json = ?')
            params.append(json.dumps(_normalize_tags(fields['tags']), ensure_ascii=False))
        if 'status' in fields and fields['status'] is not None:
            status_val = str(fields['status']).strip().lower()
            if status_val not in VALID_STATUSES:
                raise ValueError('项目状态仅支持 active 或 archived。')
            updates.append('status = ?')
            params.append(status_val)
        if 'pinned' in fields and fields['pinned'] is not None:
            if not isinstance(fields['pinned'], bool):
                raise ValueError('pinned 必须为布尔值。')
            updates.append('pinned = ?')
            params.append(1 if fields['pinned'] else 0)
        if 'notes' in fields and fields['notes'] is not None:
            updates.append('notes = ?')
            params.append(_normalize_text(fields['notes'], field='项目备注', max_len=4000))

        with self._connect() as conn:
            existing = conn.execute('SELECT id FROM projects WHERE id = ?', (pid,)).fetchone()
            if existing is None:
                raise ValueError('找不到指定的科研项目。')
            if updates:
                updates.append('updated_at = ?')
                params.append(_utc_now())
                params.append(pid)
                conn.execute(f"UPDATE projects SET {', '.join(updates)} WHERE id = ?", params)
            updated = self._fetch_one_project(conn, pid)
        assert updated is not None
        return updated

    def delete_project(self, project_id: str) -> bool:
        pid = str(project_id or '').strip()
        if not pid:
            return False
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO workspace_meta (key, value) VALUES ('default_seeded', '1')"
            )
            cur = conn.execute('DELETE FROM projects WHERE id = ?', (pid,))
            return cur.rowcount > 0

    def link_session(
        self,
        project_id: str,
        session_id: str,
        manuscript_title: str = '',
        role_label: str = 'primary',
    ) -> dict[str, Any]:
        pid = _normalize_text(project_id, field='项目编号', max_len=128, required=True)
        sid = _normalize_text(session_id, field='会话编号', max_len=128, required=True)
        title = _normalize_text(manuscript_title, field='稿件标题', max_len=240)
        role = _normalize_text(role_label or 'primary', field='会话角色标签', max_len=48, required=True)
        now = _utc_now()
        with self._connect() as conn:
            existing = conn.execute('SELECT id FROM projects WHERE id = ?', (pid,)).fetchone()
            if existing is None:
                raise ValueError('找不到指定的科研项目，无法关联会话。')
            conn.execute(
                """INSERT INTO project_sessions
                   (project_id, session_id, manuscript_title, role_label, linked_at)
                   VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT(project_id, session_id) DO UPDATE SET
                       manuscript_title = excluded.manuscript_title,
                       role_label = excluded.role_label,
                       linked_at = excluded.linked_at""",
                (pid, sid, title, role, now),
            )
            conn.execute('UPDATE projects SET updated_at = ? WHERE id = ?', (now, pid))
            row = conn.execute(
                'SELECT * FROM project_sessions WHERE project_id = ? AND session_id = ?',
                (pid, sid),
            ).fetchone()
        assert row is not None
        return self._row_to_session_link(row)

    def unlink_session(self, project_id: str, session_id: str) -> bool:
        pid = str(project_id or '').strip()
        sid = str(session_id or '').strip()
        if not pid or not sid:
            return False
        with self._connect() as conn:
            cur = conn.execute(
                'DELETE FROM project_sessions WHERE project_id = ? AND session_id = ?',
                (pid, sid),
            )
            if cur.rowcount > 0:
                conn.execute('UPDATE projects SET updated_at = ? WHERE id = ?', (_utc_now(), pid))
                return True
            return False

    def list_checklist(self, project_id: str) -> list[dict[str, Any]]:
        pid = _normalize_text(project_id, field='项目编号', max_len=128, required=True)
        with self._connect() as conn:
            rows = conn.execute(
                """SELECT * FROM custom_checklist
                   WHERE project_id = ?
                   ORDER BY completed ASC,
                            CASE WHEN due_date = '' THEN 1 ELSE 0 END ASC,
                            due_date ASC,
                            updated_at DESC""",
                (pid,),
            ).fetchall()
        return [self._row_to_checklist_item(r) for r in rows]

    def add_checklist_item(
        self,
        project_id: str,
        title: str,
        category: str = 'general',
        due_date: str = '',
    ) -> dict[str, Any]:
        pid = _normalize_text(project_id, field='项目编号', max_len=128, required=True)
        clean_title = _normalize_text(title, field='任务内容', max_len=240, required=True)
        clean_category = _normalize_text(category or 'general', field='任务分类', max_len=48, required=True)
        clean_due = _normalize_text(due_date, field='截止日期', max_len=32)
        item_id = 'chk_' + uuid4().hex[:12]
        now = _utc_now()
        with self._connect() as conn:
            existing = conn.execute('SELECT id FROM projects WHERE id = ?', (pid,)).fetchone()
            if existing is None:
                raise ValueError('找不到指定的科研项目，无法添加任务。')
            conn.execute(
                """INSERT INTO custom_checklist
                   (id, project_id, title, category, due_date, completed, updated_at)
                   VALUES (?, ?, ?, ?, ?, 0, ?)""",
                (item_id, pid, clean_title, clean_category, clean_due, now),
            )
            conn.execute('UPDATE projects SET updated_at = ? WHERE id = ?', (now, pid))
            row = conn.execute('SELECT * FROM custom_checklist WHERE id = ?', (item_id,)).fetchone()
        assert row is not None
        return self._row_to_checklist_item(row)

    def toggle_checklist_item(self, item_id: str, completed: bool | None = None) -> dict[str, Any]:
        iid = _normalize_text(item_id, field='任务编号', max_len=128, required=True)
        if completed is not None and not isinstance(completed, bool):
            raise ValueError('completed 必须为布尔值或 null。')
        now = _utc_now()
        with self._connect() as conn:
            row = conn.execute('SELECT * FROM custom_checklist WHERE id = ?', (iid,)).fetchone()
            if row is None:
                raise ValueError('找不到指定的清单任务。')
            next_val = (0 if row['completed'] else 1) if completed is None else (1 if completed else 0)
            conn.execute(
                'UPDATE custom_checklist SET completed = ?, updated_at = ? WHERE id = ?',
                (next_val, now, iid),
            )
            conn.execute('UPDATE projects SET updated_at = ? WHERE id = ?', (now, row['project_id']))
            updated = conn.execute('SELECT * FROM custom_checklist WHERE id = ?', (iid,)).fetchone()
        assert updated is not None
        return self._row_to_checklist_item(updated)

    def delete_checklist_item(self, item_id: str) -> bool:
        iid = str(item_id or '').strip()
        if not iid:
            return False
        with self._connect() as conn:
            row = conn.execute('SELECT project_id FROM custom_checklist WHERE id = ?', (iid,)).fetchone()
            if row is None:
                return False
            cur = conn.execute('DELETE FROM custom_checklist WHERE id = ?', (iid,))
            if cur.rowcount > 0:
                conn.execute('UPDATE projects SET updated_at = ? WHERE id = ?', (_utc_now(), row['project_id']))
                return True
            return False

    def snapshot(
        self,
        active_project_id: str | None = None,
        *,
        include_archived: bool = True,
    ) -> dict[str, Any]:
        with self._connect() as conn:
            self._ensure_default_workspace(conn)
            all_projects = self._fetch_projects(conn, include_archived=True)

        visible_projects = (
            all_projects if include_archived else [p for p in all_projects if p['status'] == 'active']
        )
        by_id = {p['id']: p for p in all_projects}

        chosen: dict[str, Any] | None = None
        if active_project_id and active_project_id in by_id:
            chosen = by_id[active_project_id]
        else:
            active_only = [p for p in all_projects if p['status'] == 'active']
            if active_only:
                chosen = active_only[0]
            elif all_projects:
                chosen = all_projects[0]

        active_count = sum(1 for p in all_projects if p['status'] == 'active')
        archived_count = len(all_projects) - active_count
        pinned_count = sum(1 for p in all_projects if p['pinned'])
        linked_sessions_total = sum(p['session_count'] for p in all_projects)
        checklist_total = sum(p['checklist_summary']['total'] for p in all_projects)
        checklist_completed = sum(p['checklist_summary']['completed'] for p in all_projects)

        return {
            'schema': SCHEMA,
            'projects': visible_projects,
            'active_project_id': chosen['id'] if chosen else None,
            'active_project': chosen,
            'counts': {
                'total': len(all_projects),
                'active': active_count,
                'archived': archived_count,
                'pinned': pinned_count,
                'linked_sessions_total': linked_sessions_total,
                'checklist_total': checklist_total,
                'checklist_completed': checklist_completed,
            },
            'honesty_notice': HONESTY_NOTICE,
        }
