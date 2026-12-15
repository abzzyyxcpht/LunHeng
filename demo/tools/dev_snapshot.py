"""Create or verify a standalone snapshot of this working copy of the demo."""
import argparse
from datetime import datetime, timezone
import hashlib
from html.parser import HTMLParser
import json
import ntpath
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import shutil
import stat
import subprocess
import tempfile
from uuid import uuid4
from urllib.parse import urlsplit
import zipfile


ROOT = Path(__file__).resolve().parents[1]
MANIFEST = 'DEV-SHA256.json'
FORMAT = 'lunheng.dev-snapshot.v1'
TOP = {'README.md', 'LICENSE', 'THIRD_PARTY.md', 'quickstart.py', 'start.ps1', 'setup.ps1', 'requirements.txt'}
TREES = ('prototype', 'tools', 'examples', 'ecosystem')
DEMO_DOCS = {'docs/ecosystem-usage.md', 'docs/workswarm-integration.md'}
REQUIRED = TOP | {'config/model.json', 'prototype/server.py', 'prototype/data/sample.json',
                  'prototype/web/index.html', 'tools/dev_snapshot.py'}
OMIT = {'__pycache__', 'cache', 'caches', 'tmp', 'temp', 'node_modules', 'venv', 'env', '_wsenv',
        'build', 'dist', 'logs', 'output', 'evidence', 'submission_source', 'credentials', 'secrets'}
DATA_TYPES = {'.py', '.js', '.css', '.html', '.json', '.toml', '.yaml', '.yml', '.tex', '.md', '.txt',
              '.pdf', '.csv', '.svg', '.png', '.jpg', '.webp', '.woff', '.woff2', '.zip', '.cpp', '.dll'}
SECRET_NAME = re.compile(r'(?:^|[._-])(?:credentials?|secrets?|passwords?|tokens?|api[_-]?key)(?:[._-]|$)', re.I)
SECRET_BYTES = re.compile(rb'sk-(?:cp-)?[A-Za-z0-9_-]{32,}|-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----')
SECRET_JSON = re.compile(rb'"(?:api[_-]?key|access[_-]?token|refresh[_-]?token|client[_-]?secret|password|private[_-]?key)"\s*:\s*"[^"]+', re.I)
is_reserved = getattr(ntpath, 'isreserved', lambda name: PureWindowsPath(name).is_reserved())


def omitted(part):
    lower = part.casefold()
    return lower.startswith(('.', 'tmp-', 'tmp_', 'temp-', 'temp_')) or lower in OMIT


def allowed(name):
    parts = name.split('/')
    if (not name or any(not p or omitted(p) or p.endswith((' ', '.'))
                        or is_reserved(p) for p in parts)
            or '\\' in name or ':' in name
            or (SECRET_NAME.search(parts[-1]) and name != 'prototype/web/tokens.css')):
        return False
    if name in TOP or name in DEMO_DOCS or name == 'config/model.json' or re.fullmatch(r'requirements-[\w-]+\.txt', name):
        return True
    suffix = PurePosixPath(name).suffix.casefold()
    if len(parts) < 2:
        return False
    if parts[0] == 'tools':
        return suffix in {'.py', '.ps1'}
    if parts[0] == 'examples':
        return suffix == '.docx' or suffix in DATA_TYPES - {'.py', '.js', '.css', '.html'}
    if parts[0] == 'ecosystem':
        return suffix in {'.py', '.json', '.md', '.txt', '.yaml', '.yml', '.toml'} or parts[-1] in {'LICENSE', 'NOTICE'}
    return parts[0] == 'prototype' and (suffix in DATA_TYPES or parts[-1] in {'LICENSE', 'NOTICE'})


def linked(info):
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def inventory(root):
    entries = {}

    def visit(path):
        info = path.lstat()
        if linked(info) or omitted(path.name):
            return
        if stat.S_ISDIR(info.st_mode):
            for child in sorted(path.iterdir()):
                visit(child)
        elif stat.S_ISREG(info.st_mode):
            name = path.relative_to(root).as_posix()
            if allowed(name):
                entries[name] = info

    if linked(root.lstat()):
        raise ValueError('Snapshot source is a link: ' + str(root))
    for name in sorted(TOP | set(TREES) | {'config'}):
        path = root / name
        if name == 'config':
            if not linked(path.lstat()):
                visit(path / 'model.json')
        else:
            visit(path)
    for path in sorted(root.glob('requirements-*.txt')):
        visit(path)
    docs = root / 'docs'
    if docs.is_dir() and not linked(docs.lstat()):
        for name in sorted(DEMO_DOCS):
            if (root / name).is_file():
                visit(root / name)
    missing = REQUIRED - entries.keys()
    # Catch partially deleted tracked source files even when the entry points still exist.
    if shutil.which('git'):
        git = subprocess.run(['git', '--no-optional-locks', '-C', str(root), 'ls-files', '-dz', '--', '.'],
                             capture_output=True)
        if git.returncode == 0:
            missing.update(name for raw in git.stdout.split(b'\0') if (name := os.fsdecode(raw)) and allowed(name))
    if missing:
        raise ValueError('Missing source files: ' + ', '.join(sorted(missing)))
    return entries


def check_contents(name, data):
    if SECRET_BYTES.search(data) or name.endswith('.json') and SECRET_JSON.search(data):
        raise ValueError('Credential-like content in ' + name)
    if name == 'config/model.json':
        config = json.loads(data)
        public = {'provider', 'protocol', 'model', 'base_url', 'max_tokens', 'effort', 'timeout_seconds', 'allow_localhost_http'}
        if not isinstance(config, dict) or set(config) - public or any(isinstance(v, (list, dict)) for v in config.values()):
            raise ValueError('Unexpected or private settings in config/model.json')
        url = urlsplit(config.get('base_url', ''))
        if url.username is not None or url.password is not None or url.query or url.fragment:
            raise ValueError('Model endpoint contains private URL fields')


class PageAssets(HTMLParser):
    def __init__(self):
        super().__init__()
        self.names = set()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        url = attrs.get('src') if tag == 'script' else None
        if tag == 'link' and 'stylesheet' in (attrs.get('rel') or '').lower().split():
            url = attrs.get('href')
        if url:
            parts = urlsplit(url)
            if not parts.scheme and not parts.netloc:
                self.names.add('prototype/web/' + parts.path.lstrip('/').removeprefix('./'))


def verify(archive):
    with zipfile.ZipFile(archive) as z:
        infos = z.infolist()
        names = {i.filename for i in infos}
        if (len({name.casefold() for name in names}) != len(infos) or MANIFEST not in names
                or any(i.filename != MANIFEST and not allowed(i.filename) or stat.S_ISLNK(i.external_attr >> 16)
                       or i.external_attr & stat.FILE_ATTRIBUTE_REPARSE_POINT for i in infos)):
            raise ValueError('Duplicate or unsupported ZIP member')
        manifest = json.loads(z.read(MANIFEST))
        files = manifest['files']
        if manifest['format'] != FORMAT or not isinstance(files, dict) or set(files) != names - {MANIFEST} or REQUIRED - files.keys():
            raise ValueError('Incomplete snapshot manifest')
        page = PageAssets()
        page.feed(z.read('prototype/web/index.html').decode('utf-8-sig'))
        if page.names - files.keys():
            raise ValueError('Missing workbench assets: ' + ', '.join(sorted(page.names - files.keys())))
        for name, expected in files.items():
            content = z.read(name)
            if hashlib.sha256(content).hexdigest() != expected:
                raise ValueError('SHA-256 mismatch: ' + name)
            check_contents(name, content)
    return len(files)


def create(root=ROOT):
    entries = inventory(root)
    destination = root
    for part in ('.local', 'recovery'):
        destination /= part
        destination.mkdir(exist_ok=True)
        if linked(destination.lstat()) or not destination.is_dir():
            raise ValueError('Snapshot destination must be a local directory: ' + str(destination))
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    target = destination / f'lunheng-dev-{stamp}-{uuid4().hex[:12]}.zip'
    with tempfile.TemporaryDirectory(dir=destination, prefix='.writing-') as tmp:
        pending = Path(tmp) / 'snapshot.zip'
        files = {}
        with zipfile.ZipFile(pending, 'x', compression=zipfile.ZIP_DEFLATED) as z:
            for name, info in sorted(entries.items()):
                with (root / name).open('rb') as src:
                    if not os.path.samestat(info, os.fstat(src.fileno())):
                        raise ValueError('Source changed during snapshot: ' + name)
                    data = src.read()
                check_contents(name, data)
                files[name] = hashlib.sha256(data).hexdigest()
                z.writestr(name, data)
            z.writestr(MANIFEST, json.dumps({'format': FORMAT, 'files': files}, ensure_ascii=False, indent=2) + '\n')
        verify(pending)
        after = inventory(root)
        if entries.keys() != after.keys() or any(
                not os.path.samestat(info, after[name]) or (info.st_mtime_ns, info.st_size) !=
                (after[name].st_mtime_ns, after[name].st_size) for name, info in entries.items()):
            raise ValueError('Source changed during snapshot; run create again')
        # Windows rename refuses an existing destination. POSIX link has the same no-clobber guarantee.
        if os.name == 'nt': pending.rename(target)
        else: os.link(pending, target)
    return target, len(files)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('create', help='Write a new verified ZIP under .local/recovery')
    commands.add_parser('verify', help='Check every ZIP member against its manifest').add_argument('archive', type=Path)
    args = parser.parse_args()
    try:
        archive, count = create() if args.command == 'create' else (args.archive, verify(args.archive))
    except (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile) as exc:
        parser.exit(1, f'Snapshot failed: {exc}\n')
    print(f'{archive}  ({count} files; SHA-256 verified)')


if __name__ == '__main__':
    main()

