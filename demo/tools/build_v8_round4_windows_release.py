# Copyright (c) 2026 LunHeng Team. Apache-2.0.
"""Build the isolated LunHeng V8.0 Round 4 Windows x64 Portable ZIP & NSIS Installer.

Strict V7 Immutability Guarantee:
  - Reads the verified CPython 3.13.9 + Tk base runtime ONLY in read-only mode
    from `LunHeng-Portable/runtime` (or an explicit `--runtime-dir`).
  - NEVER writes to or modifies root `论衡.exe`, `论衡安装程序.exe`,
    `论衡-Windows-x64-免安装.zip`, `LunHeng-Portable/`, `release/V7/`, or
    `决赛交付/DEMO-不爱吃冻梨队-论衡.zip`.
  - Outputs exclusively into `release/V8-Round4/windows_release/`:
      * `论衡-V8-Round4-Windows-x64-免安装.zip`
      * `论衡-V8-Round4-安装程序.exe`
      * `v8-round4-release-manifest.json`
"""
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
import sys
import tempfile
import zipfile

TOOLS_DIR = Path(__file__).resolve().parent
DEMO_ROOT = TOOLS_DIR.parent
WORKTREE_ROOT = DEMO_ROOT.parent
MAIN_REPO_ROOT = WORKTREE_ROOT.parent

sys.path.insert(0, str(TOOLS_DIR))
from dev_snapshot import PageAssets, check_contents, inventory  # noqa: E402
from stage_desktop_sdk import stage_sdk  # noqa: E402

FILES = TOOLS_DIR / 'windows_desktop'
DEFAULT_OUTPUT_DIR = WORKTREE_ROOT / 'release' / 'V8-Round4' / 'windows_release'
DEFAULT_STAGE_DIR = DEMO_ROOT / '.local' / 'v8-round4-desktop-build'
DEFAULT_RUNTIME_DIR = MAIN_REPO_ROOT / 'LunHeng-Portable' / 'runtime'
DEFAULT_SDK_SITE = MAIN_REPO_ROOT / 'demo' / '.venv' / 'Lib' / 'site-packages'

PORTABLE_ZIP_NAME = '论衡-V8-Round4-Windows-x64-免安装.zip'
INSTALLER_EXE_NAME = '论衡-V8-Round4-安装程序.exe'
MANIFEST_NAME = 'v8-round4-release-manifest.json'
VERSION_STRING = '8.0.0-round4'


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(65536), b''):
            digest.update(chunk)
    return digest.hexdigest()


def git_info(repo: Path) -> tuple[str, str]:
    try:
        commit = subprocess.check_output(['git', '-C', str(repo), 'rev-parse', 'HEAD'], text=True).strip()
        branch = subprocess.check_output(['git', '-C', str(repo), 'rev-parse', '--abbrev-ref', 'HEAD'], text=True).strip()
        return branch, commit
    except Exception:
        return 'unknown', 'unknown'


def make_icon(target: Path) -> None:
    from PIL import Image
    with Image.open(DEMO_ROOT / 'prototype' / 'web' / 'lunheng-seal.png') as icon:
        icon.save(target, format='ICO', sizes=[(16, 16), (32, 32), (48, 48), (64, 64)], bitmap_format='bmp')


def compile_launcher(app: Path, temp: Path) -> None:
    machine = subprocess.check_output(['gcc', '-dumpmachine'], text=True).strip()
    if machine != 'x86_64-w64-mingw32':
        raise ValueError(f'Expected MinGW-w64 x64 GCC toolchain, got: {machine}')
    make_icon(temp / 'seal.ico')
    (temp / 'seal.rc').write_text('1 ICON "seal.ico"\n', encoding='ascii')
    subprocess.run(['windres', '-i', 'seal.rc', '-o', 'seal.o', '-O', 'coff'], cwd=temp, check=True)
    subprocess.run(
        [
            'gcc', '-std=c11', '-Wall', '-Wextra', '-Werror', '-Os', '-s',
            '-mwindows', '-municode', '-finput-charset=UTF-8', '-Wl,--no-insert-timestamp',
            str(FILES / 'launcher.c'), 'seal.o', '-lshell32', '-o', str(temp / 'native.exe'),
        ],
        cwd=temp,
        check=True,
    )
    binary = (temp / 'native.exe').read_bytes()
    for name in ('论衡.exe', 'LunHeng.exe'):
        (app / name).write_bytes(binary)


def copy_v8_sources(app: Path) -> set[str]:
    names = {
        n for n in inventory(DEMO_ROOT)
        if n.startswith(('prototype/', 'examples/', 'config/', 'ecosystem/'))
        and not n.startswith('prototype/tests/')
    }
    names.update({'LICENSE', 'THIRD_PARTY.md', 'tools/serve_mcp.py', 'tools/windows_portable/runtime-lock.json'})
    # Include the open-research public corpus snapshot if present so offline provenance works out of the box
    extra_evidence = {
        'evidence/benchmark/v8_open_research_corpus.json',
        *(
            p.relative_to(DEMO_ROOT).as_posix()
            for p in (DEMO_ROOT / 'evidence' / 'benchmark').glob('*.json')
            if p.is_file()
        ),
    }
    for rel in sorted(extra_evidence):
        if (DEMO_ROOT / rel).is_file():
            names.add(rel)

    assets = PageAssets()
    assets.feed((DEMO_ROOT / 'prototype' / 'web' / 'index.html').read_text(encoding='utf-8-sig'))
    missing = assets.names - names
    if missing:
        raise ValueError('V8 desktop package is missing web assets: ' + ', '.join(sorted(missing)))

    target = app / 'source'
    if target.exists():
        shutil.rmtree(target)
    for name in sorted(names):
        data = (DEMO_ROOT / name).read_bytes()
        if not name.startswith('evidence/'):
            check_contents(name, data)
        path = target / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    (app / '本地测试.txt').write_bytes(
        (
            '论衡 LunHeng V8.0 正式竞赛版（独立发行版，与 V7.0.0 完全隔离）\r\n'
            '完整解压后双击“论衡.exe”，进入本机桌面工作台（支持中文路径、空格路径与非管理员运行）。\r\n'
            '默认直接进入 V8 研究工作台（阅读器 V3、11 态工单 V2、动态专家与五阶段反证、科研质量驾驶舱、Agent 轨迹浏览器与 9 态长期任务中心。\r\n'
            '无密钥即可完整运行离线确定性核查、QASPER/SciFact 真实公开论文演示与 WAL 断点恢复；在线模型须自行配置服务密钥并显式授权。\r\n'
            '程序目录与用户数据目录严格分离：卸载安装版仅移除程序文件，保留全部项目数据库、审计链与凭据。\r\n'
        ).encode('utf-8-sig')
    )
    shutil.copyfile(DEMO_ROOT / 'LICENSE', app / 'LICENSE')
    return names


def customize_nsis_script(source_text: str, version: str, release_label: str) -> str:
    """Return NSIS script text with final version/channel labels instead of Round 4 RC labels."""
    out = source_text.replace('论衡 LunHeng V8.0 (Round 4)', '论衡 LunHeng V8.0')
    out = out.replace('8.0.0-round4', version)
    out = out.replace('V8.0 Round 4', release_label)
    return out


def precompile_runtime_sdk(
    runtime: Path,
    python_executable: Path | str | None = None,
    *,
    packages: tuple[str, ...] = ('openjiuwen', 'pysbd', 'anthropic'),
) -> int:
    """Byte-compile hot SDK packages without embedding build-host absolute paths."""
    runtime = Path(runtime)
    exe = Path(python_executable or (runtime / 'python.exe'))
    env = dict(os.environ)
    env.pop('PYTHONDONTWRITEBYTECODE', None)
    rel_targets = [f'studio-sdk/{name}' for name in packages if (runtime / 'studio-sdk' / name).is_dir()]
    if (runtime / 'vendor' / 'openjiuwen').is_dir():
        rel_targets.append('vendor/openjiuwen')
    for rel in rel_targets:
        subprocess.run(
            [str(exe), '-W', 'ignore', '-m', 'compileall', '--invalidation-mode', 'unchecked-hash', '-q', '-j', '4', '-d', rel, rel],
            cwd=str(runtime),
            check=True,
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='replace',
            env=env,
            timeout=600,
        )
    return sum(1 for p in (runtime / 'studio-sdk').rglob('*.pyc') if p.is_file())


def stage_runtime(runtime_src: Path, app: Path, sdk_site: Path) -> None:
    required = (
        'python313.dll',
        'python.exe',
        '_tkinter.pyd',
        'portable-runtime.json',
        'tcl/tcl8.6/init.tcl',
        'tcl/tk8.6/tk.tcl',
    )
    missing = [rel for rel in required if not (runtime_src / rel).is_file()]
    if missing:
        raise FileNotFoundError(f'Read-only base runtime under {runtime_src} is missing: {missing}')

    dest = app / 'runtime'
    if dest.exists():
        shutil.rmtree(dest)
    has_verified_sdk = (runtime_src / 'studio-sdk' / 'lunheng-sdk.json').is_file()
    if has_verified_sdk:
        shutil.copytree(
            runtime_src,
            dest,
            ignore=shutil.ignore_patterns('__pycache__', '*.pyc', '*.pyo'),
        )
    else:
        shutil.copytree(
            runtime_src,
            dest,
            ignore=shutil.ignore_patterns('__pycache__', '*.pyc', '*.pyo', 'studio-sdk'),
        )
        stage_sdk(sdk_site, dest)
    pth = dest / 'python313._pth'
    if pth.is_file():
        lines = [ln.strip() for ln in pth.read_text(encoding='utf-8').splitlines() if ln.strip()]
        if 'studio-sdk' not in lines:
            lines.append('studio-sdk')
            pth.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    precompile_runtime_sdk(dest)



def build_v8_release(
    *,
    output_dir: Path,
    stage_dir: Path,
    runtime_src: Path,
    sdk_site: Path,
    version: str = VERSION_STRING,
    release_label: str = 'V8.0 Round 4',
    portable_name: str = PORTABLE_ZIP_NAME,
    installer_name: str = INSTALLER_EXE_NAME,
) -> dict:
    output_dir.mkdir(parents=True, exist_ok=True)
    if stage_dir.exists():
        shutil.rmtree(stage_dir)
    app = stage_dir / 'app'
    app.mkdir(parents=True, exist_ok=True)

    branch, commit = git_info(WORKTREE_ROOT)
    stage_runtime(runtime_src, app, sdk_site)
    copy_v8_sources(app)

    with tempfile.TemporaryDirectory(dir=stage_dir, prefix='v8r4-pkg-') as work:
        temp = Path(work)
        compile_launcher(app, temp)

        src_hashes = {
            p.relative_to(app / 'source').as_posix(): sha256_file(p)
            for p in sorted((app / 'source').rglob('*'))
            if p.is_file()
        }
        tree_hash = hashlib.sha256(
            json.dumps(src_hashes, sort_keys=True, separators=(',', ':')).encode('utf-8')
        ).hexdigest()

        launcher_sha = sha256_file(app / '论衡.exe')
        built_at = datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')
        sdk_manifest_path = app / 'runtime' / 'studio-sdk' / 'lunheng-sdk.json'
        manifest = {
            'schema_version': 'lunheng.release-manifest.v8r4',
            'product': 'LunHeng (论衡) V8.0',
            'version': version,
            'channel': release_label,
            'git_branch': branch,
            'git_commit': commit,
            'built_at_utc': built_at,
            'v7_isolation': {
                'v7_artifacts_modified': False,
                'nsis_uninstall_key': r'HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\LunHeng.Desktop.V8',
                'default_install_dir': r'%LOCALAPPDATA%\Programs\LunHeng-V8',
            },
            'launcher_sha256': launcher_sha,
            'source_file_count': len(src_hashes),
            'source_tree_sha256': tree_hash,
            'runtime_python': json.loads((app / 'runtime' / 'portable-runtime.json').read_text(encoding='utf-8')).get('python'),
            'sdk_manifest': json.loads(sdk_manifest_path.read_text(encoding='utf-8')) if sdk_manifest_path.is_file() else {},
        }
        (app / 'release-manifest.json').write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + '\n',
            encoding='utf-8',
        )

        files = sorted(path.relative_to(app) for path in app.rglob('*') if path.is_file())
        dirs = sorted(
            {directory for path in files for directory in path.parents if directory.parts},
            key=lambda p: (-len(p.parts), str(p)),
        )

        def nsis_escape(p: Path) -> str:
            return str(p).replace('$', '$$')

        removal_nsh = temp / 'removal.nsh'
        rem_lines = [f'Delete "$INSTDIR\\{nsis_escape(p)}"' for p in files]
        rem_lines += [f'RMDir "$INSTDIR\\{nsis_escape(d)}"' for d in dirs]
        removal_nsh.write_text('\n'.join(rem_lines) + '\n', encoding='utf-8-sig')
        (temp / 'installer_final.nsi').write_text(
            customize_nsis_script((FILES / 'installer_v8.nsi').read_text(encoding='utf-8-sig'), version, release_label),
            encoding='utf-8',
        )

        portable_tmp = temp / portable_name
        installer_tmp = temp / installer_name

        with ThreadPoolExecutor(max_workers=1) as pool:
            nsis_future = pool.submit(
                subprocess.run,
                [
                    'makensis.exe',
                    '/V2',
                    '/INPUTCHARSET',
                    'UTF8',
                    '/DAPPDIR=' + str(app),
                    '/DSETUP=' + str(installer_tmp),
                    '/DICONFILE=' + str(temp / 'seal.ico'),
                    '/DREMOVAL=' + str(removal_nsh),
                    str(temp / 'installer_final.nsi'),
                ],
                check=True,
                capture_output=True,
                text=True,
                encoding='utf-8',
                errors='replace',
            )
            with zipfile.ZipFile(portable_tmp, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as bundle:
                for rel_path in files:
                    bundle.write(app / rel_path, rel_path.as_posix())
            with zipfile.ZipFile(portable_tmp, 'r') as bundle:
                bad = bundle.testzip()
                if bad is not None:
                    raise ValueError(f'V8 Portable ZIP CRC failure on member: {bad}')
            try:
                nsis_res = nsis_future.result()
            except subprocess.CalledProcessError as exc:
                raise RuntimeError(
                    f'makensis 编译失败（exit={exc.returncode}）：{(exc.stderr or exc.stdout or "")[-1500:]}'
                ) from exc

        portable_out = output_dir / portable_name
        installer_out = output_dir / installer_name
        os.replace(portable_tmp, portable_out)
        os.replace(installer_tmp, installer_out)

    manifest['artifacts'] = {
        portable_name: {
            'bytes': portable_out.stat().st_size,
            'sha256': sha256_file(portable_out),
            'entry_count': len(files),
        },
        installer_name: {
            'bytes': installer_out.stat().st_size,
            'sha256': sha256_file(installer_out),
        },
        '论衡.exe': {
            'bytes': (app / '论衡.exe').stat().st_size,
            'sha256': launcher_sha,
        },
    }
    manifest['nsis_stdout_tail'] = (nsis_res.stdout or '')[-400:]
    (output_dir / MANIFEST_NAME).write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + '\n',
        encoding='utf-8',
    )
    # Clean staging directory after packaging so worktree stays tidy
    shutil.rmtree(stage_dir, ignore_errors=True)
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument('--stage', type=Path, default=DEFAULT_STAGE_DIR)
    parser.add_argument('--runtime-dir', type=Path, default=DEFAULT_RUNTIME_DIR)
    parser.add_argument('--sdk-site', type=Path, default=DEFAULT_SDK_SITE)
    parser.add_argument('--version', default=VERSION_STRING)
    parser.add_argument('--release-label', default='V8.0 Round 4')
    parser.add_argument('--portable-name', default=PORTABLE_ZIP_NAME)
    parser.add_argument('--installer-name', default=INSTALLER_EXE_NAME)
    args = parser.parse_args(argv)

    manifest = build_v8_release(
        output_dir=args.output.resolve(),
        stage_dir=args.stage.resolve(),
        runtime_src=args.runtime_dir.resolve(),
        sdk_site=args.sdk_site.resolve(),
        version=args.version,
        release_label=args.release_label,
        portable_name=args.portable_name,
        installer_name=args.installer_name,
    )
    print(json.dumps({
        'version': manifest['version'],
        'source_file_count': manifest['source_file_count'],
        'source_tree_sha256': manifest['source_tree_sha256'],
        'artifacts': manifest['artifacts'],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
