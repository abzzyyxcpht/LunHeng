"""Stage the public, wheel-owned dependency closure for the Windows research studio."""
from __future__ import annotations

import base64
import hashlib
from importlib.metadata import distributions
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name


def stage_worker_transports(sdk, runtime):
    # WorkSwarm keeps its isolated engine. Its live role calls need the HTTP
    # transport independently of the studio Core, even on a resumed build.
    for name in ('httpx', 'httpcore', 'certifi'):
        for path in [sdk / name, *sdk.glob(name + '-*.dist-info')]:
            target = runtime / 'vendor' / path.name
            if not target.exists():
                with TemporaryDirectory(dir=runtime.parent) as scratch:
                    pending = Path(scratch) / path.name
                    shutil.copytree(path, pending)
                    pending.rename(target)


def stage_sdk(site, runtime):
    installed = {canonicalize_name(d.metadata['Name']): d for d in distributions(path=[str(site)])}
    if 'openjiuwen' not in installed or installed['openjiuwen'].version != '0.1.19.post2':
        raise ValueError('The studio needs openjiuwen==0.1.19.post2 in ' + str(site))
    selected = {}
    visited = set()
    pending = [Requirement('openjiuwen==0.1.19.post2'), Requirement('httpx')]
    while pending:
        req = pending.pop()
        name = canonicalize_name(req.name)
        dist = installed.get(name)
        if dist is None:
            raise ValueError('Missing installed public distribution: ' + name)
        if req.specifier and not req.specifier.contains(dist.version, prereleases=True):
            raise ValueError(f'Installed {name}=={dist.version} does not satisfy {req}')
        key = (name, frozenset(req.extras))
        if key in visited:
            continue
        visited.add(key)
        selected[name] = dist
        for item in map(Requirement, dist.requires or []):
            if not item.marker or any(item.marker.evaluate({'extra': extra}) for extra in ('', *req.extras)):
                pending.append(item)
    versions = {k: d.version for k, d in sorted(selected.items())}
    dest = runtime / 'studio-sdk'
    manifest = dest / 'lunheng-sdk.json'
    if dest.exists():
        if manifest.is_file() and json.loads(manifest.read_text(encoding='utf-8'))['versions'] == versions:
            stage_worker_transports(dest, runtime)
            return
        raise ValueError('Different studio SDK already staged; use a new output')
    with TemporaryDirectory(dir=runtime.parent) as scratch:
        stage = Path(scratch) / 'sdk'
        stage.mkdir()
        count = 0
        for name, dist in sorted(selected.items()):
            if not dist.files:
                raise ValueError('Missing wheel records: ' + name)
            for member in dist.files:
                parts = member.parts
                if (not parts or '..' in parts or member.is_absolute() or
                        any(p in ('__pycache__', 'tests', 'test') for p in parts[:-1]) or
                        parts[-1] in ('direct_url.json', 'INSTALLER', 'REQUESTED', 'RECORD') or
                        member.suffix == '.pyc'):
                    continue
                src = Path(dist.locate_file(member)).resolve()
                if not src.is_relative_to(site.resolve()):
                    raise ValueError('Distribution member outside site-packages: ' + str(member))
                digest = member.hash
                if digest is None:
                    raise ValueError('Unsigned distribution content: ' + str(member))
                data = src.read_bytes()
                actual = base64.urlsafe_b64encode(hashlib.new(digest.mode, data).digest()).rstrip(b'=').decode()
                if actual != digest.value:
                    raise ValueError('Installed file differs from its wheel RECORD: ' + str(member))
                target = stage / member
                target.parent.mkdir(exist_ok=True, parents=True)
                target.write_bytes(data)
                count += 1
        (stage / manifest.name).write_text(json.dumps({'versions': versions, 'record_verified_files': count},
                                                    indent=2), encoding='utf-8')
        stage.rename(dest)
    stage_worker_transports(dest, runtime)
