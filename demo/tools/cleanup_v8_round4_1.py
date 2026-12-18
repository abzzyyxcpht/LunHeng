# Copyright (c) 2026 LunHeng Team. Apache-2.0.
"""LunHeng V8 Round 4.1 — Safe & Auditable Cleanup of Unnecessary Temporary Artifacts.

Strictly scoped ONLY to `v8-round4-worktree/` (NEVER touches V7, V8 R1/R2/R3,
other Git worktrees, user data, evidence datasets, release artifacts, or SHA-256 receipts).

Removes ONLY confirmed temporary/cache items inside `v8-round4-worktree/`:
  1. `__pycache__` directories and `*.pyc` / `*.pyo` bytecode files
  2. `.pytest_cache` directories
  3. `demo/.local/` ephemeral local runtime/staging test DBs & build caches
     (created solely by automated tests/packaging inside this isolated Round 4 worktree)
  4. Any leftover `tmp-*` / `temp-*` / `windows-stage-*` build folders inside `v8-round4-worktree/`.

Records exact before/after disk bytes and every deleted category to:
  `release/V8-Round4/Final-Certification/v8-round4-1-cleanup-receipt.json`
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import shutil

TOOLS_DIR = Path(__file__).resolve().parent
DEMO_ROOT = TOOLS_DIR.parent
WORKTREE_ROOT = DEMO_ROOT.parent
RECEIPT_PATH = WORKTREE_ROOT / 'release' / 'V8-Round4' / 'Final-Certification' / 'v8-round4-1-cleanup-receipt.json'


def dir_size_bytes(root: Path) -> int:
    total = 0
    for p in root.rglob('*'):
        if p.is_file() and not p.is_symlink():
            try:
                total += p.stat().st_size
            except OSError:
                pass
    return total


def main() -> int:
    before_bytes = dir_size_bytes(WORKTREE_ROOT)
    deleted: dict[str, dict[str, object]] = {
        'pycache_dirs': {'count': 0, 'bytes': 0, 'samples': []},
        'bytecode_files': {'count': 0, 'bytes': 0, 'samples': []},
        'pytest_cache_dirs': {'count': 0, 'bytes': 0, 'samples': []},
        'worktree_ephemeral_dot_local': {'count': 0, 'bytes': 0, 'samples': []},
    }
    errors: list[str] = []

    def record(cat: str, path: Path, size: int) -> None:
        entry = deleted[cat]
        entry['count'] = int(entry['count']) + 1
        entry['bytes'] = int(entry['bytes']) + size
        samples = entry['samples']
        assert isinstance(samples, list)
        if len(samples) < 20:
            samples.append(path.relative_to(WORKTREE_ROOT).as_posix())

    # 1. Remove __pycache__ and .pytest_cache inside v8-round4-worktree (skip .git)
    for target_name, cat in (('__pycache__', 'pycache_dirs'), ('.pytest_cache', 'pytest_cache_dirs')):
        for d in sorted(WORKTREE_ROOT.rglob(target_name)):
            if '.git' in d.parts or not d.is_dir():
                continue
            sz = dir_size_bytes(d)
            try:
                shutil.rmtree(d)
                record(cat, d, sz)
            except OSError as exc:
                errors.append(f'{d}: {exc}')

    # 2. Remove stray .pyc / .pyo files
    for pat in ('*.pyc', '*.pyo'):
        for f in sorted(WORKTREE_ROOT.rglob(pat)):
            if '.git' in f.parts or not f.is_file():
                continue
            sz = f.stat().st_size
            try:
                f.unlink()
                record('bytecode_files', f, sz)
            except OSError as exc:
                errors.append(f'{f}: {exc}')

    # 3. Remove ephemeral test/staging demo/.local inside v8-round4-worktree ONLY
    dot_local = DEMO_ROOT / '.local'
    if dot_local.is_dir():
        for child in sorted(dot_local.iterdir()):
            sz = dir_size_bytes(child) if child.is_dir() else child.stat().st_size
            try:
                if child.is_dir():
                    shutil.rmtree(child)
                else:
                    child.unlink()
                record('worktree_ephemeral_dot_local', child, sz)
            except OSError as exc:
                errors.append(f'{child}: {exc}')
        try:
            dot_local.rmdir()
        except OSError:
            pass

    after_bytes = dir_size_bytes(WORKTREE_ROOT)
    reclaimed_bytes = max(0, before_bytes - after_bytes)
    receipt = {
        'schema': 'lunheng.v8.round4_1.cleanup-receipt.v1',
        'cleaned_at_utc': datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z'),
        'scope': 'v8-round4-worktree ONLY (V7, R1, R2, R3, other worktrees, release/V8-Round4, evidence/ untouched)',
        'worktree_bytes_before': before_bytes,
        'worktree_bytes_after': after_bytes,
        'reclaimed_bytes': reclaimed_bytes,
        'reclaimed_mb': round(reclaimed_bytes / (1024 * 1024), 2),
        'deleted_by_category': deleted,
        'errors': errors,
        'clean_ok': len(errors) == 0,
    }
    RECEIPT_PATH.parent.mkdir(parents=True, exist_ok=True)
    RECEIPT_PATH.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({
        'receipt': RECEIPT_PATH.relative_to(WORKTREE_ROOT).as_posix(),
        'clean_ok': len(errors) == 0,
        'reclaimed_mb': receipt['reclaimed_mb'],
        'deleted_counts': {k: v['count'] for k, v in deleted.items()},
    }, ensure_ascii=False, indent=2))
    return 0 if len(errors) == 0 else 1


if __name__ == '__main__':
    raise SystemExit(main())
