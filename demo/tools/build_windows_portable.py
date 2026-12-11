"""Build an offline Windows x64 workbench from pinned, hash-checked upstream archives."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import struct
import subprocess
import tempfile
import urllib.request
import zipfile

from dev_snapshot import ROOT, check_contents, inventory

BUILD = Path(__file__).resolve().parent / 'windows_portable'
ENGINE = 'openjiuwen/agent_teams/workflow/engine/'
DEFAULT_ROOT = ROOT / '.local' / 'first-release'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def acquire(record, cache, offline):
    cache.mkdir(parents=True, exist_ok=True)
    path = cache / record['filename']
    if path.is_file() and sha(path) == record['sha256']:
        return path
    if offline:
        raise ValueError(f'Missing or incorrect cached archive: {path.name}')
    with tempfile.NamedTemporaryFile(dir=cache, delete=False) as temp:
        part = Path(temp.name)
    try:
        with urllib.request.urlopen(record['url'], timeout=90) as download, part.open('wb') as output:
            shutil.copyfileobj(download, output)
        if sha(part) != record['sha256']:
            raise ValueError(f'Unexpected SHA-256 for {path.name}')
        os.replace(part, path)
    finally:
        part.unlink(missing_ok=True)
    return path


def unzip(archive, target, include=None):
    with zipfile.ZipFile(archive) as package:
        for item in package.infolist():
            if item.is_dir() or include and not include(item.filename):
                continue
            rel = PurePosixPath(item.filename)
            if rel.is_absolute() or '..' in rel.parts or '\\' in item.filename or ':' in item.filename:
                raise ValueError('Invalid archive member ' + item.filename)
            path = target / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            with package.open(item) as source, path.open('wb') as dest:
                shutil.copyfileobj(source, dest)


def copy_source(source):
    files = set(inventory(ROOT))
    files.update('tools/windows_portable/' + name for name in ('launcher.c', 'runtime-lock.json', 'README.md'))
    for name in sorted(files):
        data = (ROOT / name).read_bytes()
        check_contents(name, data)
        path = source / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


def launcher(root, tmp):
    machine = subprocess.check_output(['gcc', '-dumpmachine'], text=True).strip()
    if machine != 'x86_64-w64-mingw32':
        raise ValueError('The launcher requires x86_64-w64-mingw32 GCC and windres.')
    image = (ROOT / 'prototype' / 'web' / 'lunheng-seal.png').read_bytes()
    if image[:8] != b'\x89PNG\r\n\x1a\n' or struct.unpack('>II', image[16:24]) != (256, 256):
        raise ValueError('The application icon must be a 256 x 256 PNG.')
    (tmp / 'seal.ico').write_bytes(struct.pack('<HHHBBBBHHII', 0, 1, 1, 0, 0, 0, 0, 1, 32, len(image), 22) + image)
    (tmp / 'seal.rc').write_text('1 ICON "seal.ico"\n', encoding='ascii')
    subprocess.run(['windres', '-i', 'seal.rc', '-o', 'seal.o', '-O', 'coff'], cwd=tmp, check=True)
    subprocess.run(['gcc', '-std=c11', '-Wall', '-Wextra', '-Werror', '-municode', '-Os', '-s', '-static-libgcc',
                    '-Wl,--no-insert-timestamp', str(BUILD / 'launcher.c'), 'seal.o', '-o', str(root / '论衡.exe')],
                   cwd=tmp, check=True)


def build(output, cache, offline):
    if output.exists():
        raise ValueError('Output already exists. Choose a new directory: ' + str(output))
    output.parent.mkdir(parents=True, exist_ok=True)
    spec = json.loads((BUILD / 'runtime-lock.json').read_text(encoding='utf-8'))
    with tempfile.TemporaryDirectory(dir=output.parent, prefix='portable-build-') as directory:
        tmp = Path(directory)
        root = tmp / 'release'
        runtime = root / 'runtime'
        python = spec['python']
        unzip(acquire(python, cache, offline), runtime)
        # Embedded Python intentionally ignores machine-wide packages and PYTHONPATH.
        (runtime / 'python313._pth').write_text('python313.zip\n.\nvendor\n..\\source\n', encoding='ascii')
        for record in spec['wheels']:
            wheel = acquire(record, cache, offline)
            if record['name'] == 'openjiuwen':
                # This upstream engine is explicitly runnable in isolation.
                # Keep its original package location without importing the full
                # agent_teams application, its stores or its channel providers.
                unzip(wheel, runtime / 'vendor', lambda name: name.startswith(ENGINE))
                with zipfile.ZipFile(wheel) as package:
                    licenses = [name for name in package.namelist() if '.dist-info/' in name
                                and any(token in name.upper() for token in ('LICENSE', 'NOTICE', 'COPYING'))]
                    if not licenses:
                        raise ValueError('Upstream openJiuwen license missing')
                    for name in licenses:
                        path = runtime / 'licenses' / 'openjiuwen' / name
                        path.parent.mkdir(parents=True, exist_ok=True)
                        path.write_bytes(package.read(name))
                engine = {'name': record['name'], 'version': record['version'], 'upstream_path': ENGINE,
                          'wheel_sha256': record['sha256']}
            else:
                unzip(wheel, runtime / 'vendor')
        (runtime / 'portable-runtime.json').write_text(json.dumps(
            {'format': 'lunheng.windows-portable.v1', 'platform': 'windows-amd64', 'python': python['version'],
             'swarmflow_engine': engine, 'distribution_lock': '../source/tools/windows_portable/runtime-lock.json'},
            indent=2) + '\n', encoding='utf-8')
        copy_source(root / 'source')
        launcher(root, tmp)
        root.rename(output)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=DEFAULT_ROOT / 'windows', help='New output directory')
    parser.add_argument('--cache', type=Path, default=DEFAULT_ROOT / 'cache')
    parser.add_argument('--offline', action='store_true', help='Require hash-matching archives in cache')
    args = parser.parse_args()
    build(args.output.resolve(), args.cache.resolve(), args.offline)
    print(args.output.resolve())
