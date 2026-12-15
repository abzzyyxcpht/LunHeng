"""Build the Windows x64 native application, portable ZIP and per-user installer."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import zipfile

from build_windows_portable import acquire, build as build_portable
from dev_snapshot import ROOT, PageAssets, check_contents, inventory
from release_helpers import relative_name

OUT = ROOT / '.local/desktop-release'
FILES = Path(__file__).resolve().parent / 'windows_desktop'
TK = {
    'filename': 'tcltk-3.13.9-amd64.msi',
    'url': 'https://www.python.org/ftp/python/3.13.9/amd64/tcltk.msi',
    'sha256': '57c32ee9ef43fcdc9e94f6cb630e4732cff1713491ed16e3aa3c4dfc0ae1c147',
}
PORTABLE = '论衡-Windows-x64-免安装.zip'
INSTALLER = '论衡安装程序.exe'


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def take_runtime(archive, destination):
    receipt = archive.with_name(archive.name + '.sha256').read_text(encoding='utf-8-sig').split()[0]
    if sha(archive) != receipt.lower():
        raise ValueError('The base archive does not match its receipt.')
    with zipfile.ZipFile(archive) as bundle:
        hashes = json.loads(bundle.read('SHA256.json'))
        if not {'runtime/python313.dll', 'runtime/python.exe', 'runtime/portable-runtime.json'} <= hashes.keys():
            raise ValueError('Missing base runtime.')
        for name, expected in hashes.items():
            if not name.startswith('runtime/'):
                continue
            path = destination / relative_name(name)
            data = bundle.read(name)
            if hashlib.sha256(data).hexdigest() != expected:
                raise ValueError('Damaged runtime component: ' + name)
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_bytes(data)


def add_tk(cache, runtime, temp, offline):
    # Use the PSF's optional component matching the exact official CPython build.
    if json.loads((runtime / 'portable-runtime.json').read_text())['python'] != '3.13.9':
        raise ValueError('The Tk distribution requires CPython 3.13.9 x64.')
    msi = acquire(TK, cache, offline)
    extracted = temp / 'tk-msi'
    subprocess.run(['msiexec.exe', '/a', str(msi), '/qn', 'TARGETDIR=' + str(extracted)], check=True)
    for name in ('_tkinter.pyd', 'tcl86t.dll', 'tk86t.dll', 'zlib1.dll'):
        shutil.copyfile(extracted / 'DLLs' / name, runtime / name)
    shutil.copytree(extracted / 'Lib/tkinter', runtime / 'vendor/tkinter',
                    ignore=shutil.ignore_patterns('__pycache__', 'test'))
    for folder in ('tcl8', 'tcl8.6', 'tk8.6'):
        shutil.copytree(extracted / 'tcl' / folder, runtime / 'tcl' / folder,
                        ignore=shutil.ignore_patterns('demos', '__pycache__'))


def copy_sources(app):
    names = {n for n in inventory(ROOT) if n.startswith(('prototype/', 'examples/', 'config/', 'ecosystem/'))
             and not n.startswith('prototype/tests/')}
    names.update({'LICENSE', 'THIRD_PARTY.md', 'tools/windows_portable/runtime-lock.json'})
    assets = PageAssets()
    assets.feed((ROOT / 'prototype/web/index.html').read_text(encoding='utf-8-sig'))
    missing = assets.names - names
    if missing:
        raise ValueError('Desktop package is missing web assets: ' + ', '.join(sorted(missing)))
    target = app / 'source'
    for name in sorted(names):
        data = (ROOT / name).read_bytes()
        check_contents(name, data)
        path = target / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    (app / '本地测试.txt').write_bytes(
        ('完整解压后双击“论衡.exe”，进入本机桌面工作台。\r\n'
         '左侧“研究工作室”通过本机浏览器打开证据调查、双轨蜂群、经验库与模型设置，关闭桌面窗口即停止服务。\r\n'
         '无密钥可运行确定性调查与回放。在线模型须自行配置服务及密钥并授权发送材料。\r\n'
         '加载 Word 稿例后开始核查，初稿显示 1 项已确认、3 项待核实。'
         '提交配套修订稿后，核对该工单的关闭记录。\r\n'
         '使用安装版时，可从开始菜单打开“论衡”，从 Windows 设置卸载。\r\n'
         '会话与已导出的文件在卸载后保留。\r\n').encode('utf-8-sig'))
    shutil.copyfile(ROOT / 'LICENSE', app / 'LICENSE')
    return names


def make_icon(target):
    from PIL import Image
    with Image.open(ROOT / 'prototype/web/lunheng-seal.png') as icon:
        icon.save(target, format='ICO', sizes=[(16, 16), (32, 32), (48, 48), (64, 64)], bitmap_format='bmp')


def compile_launcher(app, temp):
    if subprocess.check_output(['gcc', '-dumpmachine'], text=True).strip() != 'x86_64-w64-mingw32':
        raise ValueError('Use the MinGW-w64 x64 GCC toolchain.')
    make_icon(temp / 'seal.ico')
    (temp / 'seal.rc').write_text('1 ICON "seal.ico"\n', encoding='ascii')
    subprocess.run(['windres', '-i', 'seal.rc', '-o', 'seal.o', '-O', 'coff'], cwd=temp, check=True)
    subprocess.run(['gcc', '-std=c11', '-Wall', '-Wextra', '-Werror', '-Os', '-s', '-mwindows', '-municode',
                    '-finput-charset=UTF-8', '-Wl,--no-insert-timestamp', str(FILES / 'launcher.c'), 'seal.o',
                    '-lshell32', '-o', str(temp / 'native.exe')], cwd=temp, check=True)
    binary = (temp / 'native.exe').read_bytes()
    for name in ('论衡.exe', 'LunHeng.exe'):
        target = app / name
        if not target.exists() or target.read_bytes() != binary:
            target.write_bytes(binary)


def prepare(out, archive, offline):
    app = out / 'app'
    if app.exists():
        raise ValueError('Application directory already exists. Choose a new output or use package.')
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out, prefix='windows-stage-') as work:
        temp = Path(work)
        stage = temp / 'app'
        stage.mkdir()
        if archive:
            take_runtime(archive.resolve(), stage)
        else:
            base = temp / 'base'
            build_portable(base, out / 'cache', offline)
            (base / 'runtime').rename(stage / 'runtime')
        add_tk(out / 'cache', stage / 'runtime', temp, offline)
        copy_sources(stage)
        compile_launcher(stage, temp)
        stage.rename(app)


def package(out, sdk_site=None):
    app = out / 'app'
    required = ('runtime/python313.dll', 'runtime/python.exe', 'runtime/_tkinter.pyd',
                'runtime/tcl/tcl8.6/init.tcl', 'runtime/tcl/tk8.6/tk.tcl')
    if not all((app / name).is_file() for name in required):
        raise ValueError('Run prepare to create the complete Windows runtime first.')
    from stage_desktop_sdk import stage_sdk
    stage_sdk(sdk_site or ROOT / '.venv/Lib/site-packages', app / 'runtime')
    names = copy_sources(app)
    actual = {p.relative_to(app / 'source').as_posix() for p in (app / 'source').rglob('*') if p.is_file()}
    if names != actual:
        raise ValueError('The staged application has extra sources. Run prepare in a new output directory.')
    if not {'prototype/desktop_app.py', 'prototype/desktop_settings.py', 'prototype/desktop_assistant.py',
            'prototype/desktop_home.py', 'prototype/desktop_evidence_ui.py', 'prototype/desktop_notebook.py'} <= names:
        raise ValueError('Missing desktop interface modules or artwork.')
    with tempfile.TemporaryDirectory(dir=out, prefix='windows-package-') as work:
        temp = Path(work)
        compile_launcher(app, temp)
        src_hashes = {
            p.relative_to(app / 'source').as_posix(): sha(p)
            for p in sorted((app / 'source').rglob('*')) if p.is_file()
        }
        tree_hash = hashlib.sha256(
            json.dumps(src_hashes, sort_keys=True, separators=(',', ':')).encode('utf-8')
        ).hexdigest()
        manifest = {
            'schema_version': 'lunheng.release-manifest.v7',
            'product': 'LunHeng (论衡)',
            'version': '7.0.0',
            'channel': 'Flagship V7 Final Release',
            'built_at_utc': datetime.now(timezone.utc).isoformat(),
            'launcher_sha256': sha(app / '论衡.exe'),
            'source_file_count': len(src_hashes),
            'source_tree_sha256': tree_hash,
            'runtime_python': json.loads((app / 'runtime/portable-runtime.json').read_text(encoding='utf-8')).get('python'),
            'sdk_manifest': json.loads((app / 'runtime/studio-sdk/lunheng-sdk.json').read_text(encoding='utf-8'))
            if (app / 'runtime/studio-sdk/lunheng-sdk.json').is_file() else {},
        }
        (app / 'release-manifest.json').write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8'
        )
        files = sorted(path.relative_to(app) for path in app.rglob('*') if path.is_file())
        dirs = sorted({directory for path in files for directory in path.parents if directory.parts},
                      key=lambda path: (-len(path.parts), str(path)))
        remove = temp / 'removal.nsh'
        def nsis(path):
            return str(path).replace('$', '$$')
        lines = [f'Delete "$INSTDIR\\{nsis(p)}"' for p in files]
        lines += [f'RMDir "$INSTDIR\\{nsis(p)}"' for p in dirs]
        remove.write_text('\n'.join(lines), encoding='utf-8-sig')
        with ThreadPoolExecutor(max_workers=1) as pool:
            installer = pool.submit(subprocess.run, ['makensis.exe', '/V2', '/INPUTCHARSET', 'UTF8',
                                    '/DAPPDIR=' + str(app), '/DSETUP=' + str(temp / INSTALLER),
                                    '/DICONFILE=' + str(temp / 'seal.ico'), '/DREMOVAL=' + str(remove),
                                    str(FILES / 'installer.nsi')], check=True)
            with zipfile.ZipFile(temp / PORTABLE, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as bundle:
                for path in files:
                    bundle.write(app / path, path.as_posix())
            with zipfile.ZipFile(temp / PORTABLE) as bundle:
                if bundle.testzip():
                    raise ValueError('Portable ZIP failed CRC validation.')
            installer.result()
        for name in (INSTALLER, PORTABLE):
            os.replace(temp / name, out / name)
        receipt = {name: {'bytes': (out / name).stat().st_size, 'sha256': sha(out / name)}
                   for name in (INSTALLER, PORTABLE)}
        print(json.dumps(receipt, ensure_ascii=False))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('prepare', 'package', 'build'))
    parser.add_argument('--output', type=Path, default=OUT)
    parser.add_argument('--sdk-site', type=Path, help='Pinned application environment site-packages for the studio SDK')
    parser.add_argument('--runtime-archive', type=Path, help='Verified first-release ZIP and its sidecar')
    parser.add_argument('--offline', action='store_true', help='Only use previously cached official downloads')
    options = parser.parse_args()
    out = options.output.resolve()
    if options.action != 'package':
        prepare(out, options.runtime_archive, options.offline)
    if options.action != 'prepare':
        package(out, options.sdk_site)
