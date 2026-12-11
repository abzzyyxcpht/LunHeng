"""Per-user desktop preferences and editable resources shared by desktop windows."""

import json
import os
from contextlib import contextmanager
from pathlib import Path
import sqlite3
import sys
from urllib.parse import urlsplit
from uuid import UUID, uuid4

DEFAULTS = {
    'theme': 'paper',
    'font_size': 11,
    'notifications': True,
    'shortcuts': True,
    'compact': False,
    'output_language': 'zh-CN',
    'assistant_name': '论衡助手',
    'instructions': '',
    'memory_enabled': True,
    'tools_enabled': True,
    'network_enabled': False,
    'model_config': {},
    'window_geometry': '',
    'window_zoomed': False,
}
CHOICES = {'theme': ('paper', 'light', 'dark'), 'output_language': ('zh-CN', 'en', 'auto')}
KINDS = {
    'memory',
    'project',
    'agent',
    'plugin',
    'mcp',
    'skill',
    'command',
    'hook',
    'remote',
    'cloud',
    'connection',
}
LIMIT_ENTRIES = 1000


def data_folder(folder=None):
    if folder:
        return Path(folder).expanduser().resolve()
    if sys.platform == 'win32':
        return Path(os.environ.get('LOCALAPPDATA') or Path.home()) / 'LunHeng' / 'workbench'
    if sys.platform == 'darwin':
        return Path.home() / 'Library' / 'Application Support' / 'LunHeng' / 'workbench'
    xdg = Path(os.environ.get('XDG_DATA_HOME') or '')
    return (xdg if xdg.is_absolute() else Path.home() / '.local/share') / 'lunheng' / 'workbench'


@contextmanager
def connect(folder):
    path = data_folder(folder)
    path.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path / 'desktop-settings.sqlite3', timeout=10)
    try:
        with db:
            db.execute('CREATE TABLE IF NOT EXISTS preferences (key TEXT PRIMARY KEY, value TEXT NOT NULL)')
            db.execute(
                'CREATE TABLE IF NOT EXISTS resources (id TEXT PRIMARY KEY, kind TEXT NOT NULL, name TEXT NOT NULL, value TEXT NOT NULL)'
            )
            yield db
    finally:
        db.close()


def clean_values(values):
    if not isinstance(values, dict) or values.keys() - DEFAULTS.keys():
        raise ValueError('包含无法识别的设置项。')
    out = dict(values)
    for key, value in values.items():
        if key == 'model_config':
            from .model_adapter import ModelError, _configuration

            if not isinstance(value, dict):
                raise ValueError('模型配置须为对象。')
            try:
                out[key] = _configuration(value)
            except (ModelError, TypeError, AttributeError):
                raise ValueError(
                    '模型配置无效。请核对模型名称、HTTPS 地址、预算与超时，密钥须单独设置。'
                ) from None
        elif key in CHOICES:
            if value not in CHOICES[key]:
                raise ValueError('所选设置值无效。')
        elif type(value) != type(DEFAULTS[key]):
            raise ValueError('设置值类型有误。')
        elif key == 'font_size' and not 9 <= value <= 18:
            raise ValueError('字号范围是 9 至 18。')
        elif key == 'instructions' and len(value) > 8000:
            raise ValueError('个性化指令最多 8000 字。')
        elif key == 'assistant_name' and (not value.strip() or len(value) > 64):
            raise ValueError('助手名称须为 1 至 64 字。')
    return out


def load_settings(data_dir=None):
    from .model_adapter import _configuration

    with connect(data_dir) as db:
        saved = {key: json.loads(value) for key, value in db.execute('SELECT key,value FROM preferences')}
    return {**DEFAULTS, 'model_config': _configuration(), **saved}


def _write_settings(db, values):
    db.executemany(
        'INSERT OR REPLACE INTO preferences VALUES (?,?)',
        [(k, json.dumps(v, ensure_ascii=False)) for k, v in values.items()],
    )


def save_settings(data_dir, changes):
    values = clean_values(changes)
    with connect(data_dir) as db:
        _write_settings(db, values)
    return load_settings(data_dir)


def validated_entry(kind, name, value, ident):
    if kind not in KINDS or not isinstance(name, str) or not 1 <= len(name.strip()) <= 120:
        raise ValueError('条目类型无效或名称不在 1 至 120 字内。')
    if not isinstance(value, str) or not value.strip() or len(value) > 8192 or '\0' in value:
        raise ValueError('内容须为 1 至 8192 字的文本。')
    try:
        if UUID(ident).hex != ident:
            raise ValueError
    except (AttributeError, TypeError, ValueError):
        raise ValueError('归档中有无效条目标识。') from None
    if kind in {'cloud', 'connection', 'remote'}:
        url = urlsplit(value)
        if (
            url.scheme != 'https'
            or not url.hostname
            or url.username
            or url.password
            or url.query
            or url.fragment
        ):
            raise ValueError('请填写无账号、密码、参数及片段的 HTTPS 管理地址。')
    return ident, kind, name.strip(), value.strip()


def list_entries(data_dir, kind):
    if kind not in KINDS:
        raise ValueError('无法识别的条目类别。')
    with connect(data_dir) as db:
        rows = db.execute(
            'SELECT id,name,value FROM resources WHERE kind=? ORDER BY name,id', (kind,)
        ).fetchall()
    return [dict(zip(('id', 'name', 'value'), row)) for row in rows]


def save_entry(data_dir, kind, name, value, ident=None):
    row = validated_entry(kind, name, value, ident or uuid4().hex)
    with connect(data_dir) as db:
        db.execute('BEGIN IMMEDIATE')
        if ident:
            if not db.execute(
                'UPDATE resources SET name=?,value=? WHERE id=? AND kind=?', (row[2], row[3], ident, kind)
            ).rowcount:
                raise ValueError('条目已移除，请刷新。')
        else:
            if db.execute('SELECT count(*) FROM resources').fetchone()[0] >= LIMIT_ENTRIES:
                raise ValueError('本地条目已满，请先归档并移除用不到的条目。')
            db.execute('INSERT INTO resources VALUES (?,?,?,?)', row)
    return row[0]


def delete_entry(data_dir, kind, ident):
    with connect(data_dir) as db:
        return bool(db.execute('DELETE FROM resources WHERE id=? AND kind=?', (ident, kind)).rowcount)


def archive_settings(data_dir):
    with connect(data_dir) as db:
        db.execute('BEGIN')
        values = {k: json.loads(v) for k, v in db.execute('SELECT key,value FROM preferences')}
        items = [
            dict(zip(('id', 'kind', 'name', 'value'), row))
            for row in db.execute('SELECT id,kind,name,value FROM resources ORDER BY kind,name,id')
        ]
    return {'format': 'lunheng.desktop.settings.v1', 'settings': values, 'entries': items}


def import_settings(data_dir, archive):
    if not isinstance(archive, dict) or archive.get('format') != 'lunheng.desktop.settings.v1':
        raise ValueError('请选择本应用导出的设置归档。')
    values = clean_values(archive.get('settings'))
    entries = archive.get('entries')
    if not isinstance(entries, list) or len(entries) > LIMIT_ENTRIES:
        raise ValueError('归档条目过多或格式有误。')
    rows = []
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != {'id', 'kind', 'name', 'value'}:
            raise ValueError('归档条目字段缺失。')
        rows.append(validated_entry(entry['kind'], entry['name'], entry['value'], entry['id']))
    if len({r[0] for r in rows}) != len(rows):
        raise ValueError('归档包含重复条目。')
    with connect(data_dir) as db:
        db.execute('BEGIN IMMEDIATE')
        _write_settings(db, values)
        db.executemany('INSERT OR REPLACE INTO resources VALUES (?,?,?,?)', rows)
        if db.execute('SELECT count(*) FROM resources').fetchone()[0] > LIMIT_ENTRIES:
            raise ValueError('合并后的条目超出容量。')
