# Copyright (c) 2026 LunHeng Team. Apache-2.0.
"""对最终发布的 Windows 便携 ZIP 实测 30 分钟长稳（全部临时文件留在工作区内并自动清理）。"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import zipfile

DEMO_ROOT = Path(__file__).resolve().parents[1]
WORKTREE_ROOT = DEMO_ROOT.parent

for p in (str(DEMO_ROOT), str(DEMO_ROOT / 'tools')):
    if p not in sys.path:
        sys.path.insert(0, p)

from run_v8_final_soak import run_soak  # noqa: E402


def sha256_file(path: Path) -> str:
    """流式计算文件 SHA-256。"""
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(4 * 1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def run_portable_soak(
    zip_path: Path,
    *,
    duration_s: float = 1815.0,
    workers: int = 4,
    pipeline_every: int = 32,
    output: Path | None = None,
) -> dict:
    """把便携包解压到工作树内短路径临时目录，使用包内 runtime/python.exe 跑真实长稳。"""
    zip_path = zip_path.resolve()
    digest = sha256_file(zip_path)
    stage = Path(tempfile.mkdtemp(prefix='.se', dir=str(WORKTREE_ROOT)))
    out_path = output or (DEMO_ROOT / 'evidence' / 'final' / 'v8_final_soak_receipt.json')
    old_temp = {k: os.environ.get(k) for k in ('TEMP', 'TMP', 'TMPDIR')}
    tmp_dir = stage / 'tmp'
    tmp_dir.mkdir(parents=True, exist_ok=True)
    import sys as _sys
    power_guard_active = False
    if _sys.platform == 'win32':
        import ctypes
        # ES_CONTINUOUS | ES_SYSTEM_REQUIRED：长稳期间禁止系统进入睡眠/后台深度节电
        if ctypes.windll.kernel32.SetThreadExecutionState(0x80000001):
            power_guard_active = True
    try:
        with zipfile.ZipFile(zip_path) as zf:
            zf.extractall(stage)
        py_exe = stage / 'runtime' / 'python.exe'
        src_dir = stage / 'source'
        if not py_exe.is_file() or not (src_dir / 'prototype' / 'server.py').is_file():
            raise RuntimeError(f'便携包布局不完整：{zip_path}')
        os.environ['TEMP'] = str(tmp_dir)
        os.environ['TMP'] = str(tmp_dir)
        os.environ.pop('TMPDIR', None)
        rep = run_soak(
            python_exe=py_exe,
            source_dir=src_dir,
            db_dir=stage / 'db',
            duration_s=duration_s,
            engine='openjiuwen-workflow',
            workers=workers,
            pipeline_every=pipeline_every,
        )
        rep['tested_artifact'] = {
            'name': zip_path.name,
            'sha256': digest,
            'bytes': zip_path.stat().st_size,
            'extracted_inside_worktree': True,
        }
    finally:
        if power_guard_active and _sys.platform == 'win32':
            import ctypes
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
        for k, v in old_temp.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(stage, ignore_errors=True)

    rep['worktree_temp_cleaned'] = not stage.exists()
    rep['completed_at_utc'] = rep.get('completed_at_utc') or datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding='utf-8')
    return rep


def main(argv: list[str] | None = None) -> int:
    default_zip = WORKTREE_ROOT / 'release' / 'V8-Final' / 'windows_release' / 'LunHeng-v8.0.0-Windows-x64-Portable.zip'
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--zip', type=Path, default=default_zip)
    parser.add_argument('--duration-s', type=float, default=1815.0)
    parser.add_argument('--workers', type=int, default=4)
    parser.add_argument('--pipeline-every', type=int, default=32)
    parser.add_argument('--output', type=Path, default=DEMO_ROOT / 'evidence' / 'final' / 'v8_final_soak_receipt.json')
    args = parser.parse_args(argv)
    rep = run_portable_soak(
        args.zip, duration_s=args.duration_s, workers=args.workers,
        pipeline_every=args.pipeline_every, output=args.output.resolve(),
    )
    print(json.dumps({
        k: rep.get(k)
        for k in ('passed', 'duration_loop_s', 'requests_total', 'errors_count', 'v8_pipeline_calls', 'v8_pipeline_ok', 'port_released_after_stop', 'worktree_temp_cleaned')
    }, ensure_ascii=False, indent=2), flush=True)
    return 0 if rep.get('passed') else 1


if __name__ == '__main__':
    raise SystemExit(main())
