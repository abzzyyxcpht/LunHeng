# Copyright (c) 2026 LunHeng Team. Apache-2.0.
"""LunHeng V8 Round 4.1 — Stage 6 Complete Cross-Version Regression Runner (Low-Memory Batched).

Runs EVERY pytest suite across the repository (V8 Round 4, Round 3, Round 2,
Round 1, V7, V6, V5, Core/CLI/FastMCP/Native MCP, Desktop, Security & Upstream
Candidate) in 5 low-priority, single-process sequential pytest batches using
JUnit XML reporting. This avoids spawning 111 separate Python interpreters
(keeping peak RAM low and preventing Windows Defender thrashing) while still
capturing exact per-suite PASS/FAIL/SKIP/ERROR counts without altering any
historical test expectation.

Writes receipt to `release/V8-Round4/Final-Certification/v8-round4-1-full-regression-receipt.json`.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET

TOOLS_DIR = Path(__file__).resolve().parent
DEMO_ROOT = TOOLS_DIR.parent
WORKTREE_ROOT = DEMO_ROOT.parent
TESTS_DIR = DEMO_ROOT / 'prototype' / 'tests'
UPSTREAM_TEST = WORKTREE_ROOT / 'release' / 'V8-Round4' / 'upstream_contributions' / 'test_upstream_candidate.py'
RECEIPT_PATH = WORKTREE_ROOT / 'release' / 'V8-Round4' / 'Final-Certification' / 'v8-round4-1-full-regression-receipt.json'


def classify_group(name: str) -> str:
    if 'round4' in name or 'upstream_candidate' in name:
        return 'V8_Round4'
    if 'round3' in name:
        return 'V8_Round3'
    if 'round2' in name or 'quality_v2' in name or 'expert_collaboration_v2' in name or 'ticket_and_innovations_v2' in name:
        return 'V8_Round2'
    if name.startswith('test_v8_'):
        return 'V8_Round1'
    if name.startswith('test_v7_'):
        return 'V7_Flagship'
    if name.startswith('test_v6_'):
        return 'V6_Flagship'
    if name.startswith('test_v5_'):
        return 'V5_Flagship'
    return 'Core_CLI_MCP_Desktop'


def parse_junit_by_file(xml_path: Path, batch_files: list[Path]) -> dict[str, dict]:
    stem_to_rel = {f.stem: f.relative_to(WORKTREE_ROOT).as_posix() for f in batch_files}
    per_file: dict[str, dict] = {
        rel: {'passed': 0, 'failed': 0, 'skipped': 0, 'errors': 0, 'elapsed_ms': 0.0, 'failure_tail': ''}
        for rel in stem_to_rel.values()
    }
    if not xml_path.is_file():
        return per_file
    tree = ET.parse(xml_path)
    root = tree.getroot()
    for tc in root.iter('testcase'):
        classname = tc.attrib.get('classname', '')
        matched_rel = None
        for part in reversed(classname.split('.')):
            if part in stem_to_rel:
                matched_rel = stem_to_rel[part]
                break
        if matched_rel is None:
            for stem, rel in stem_to_rel.items():
                if stem in classname:
                    matched_rel = rel
                    break
        if matched_rel is None:
            matched_rel = next(iter(per_file))
        rec = per_file[matched_rel]
        try:
            rec['elapsed_ms'] = round(rec['elapsed_ms'] + float(tc.attrib.get('time', '0')) * 1000.0, 2)
        except ValueError:
            pass
        fail = tc.find('failure')
        err = tc.find('error')
        skip = tc.find('skipped')
        if fail is not None:
            rec['failed'] += 1
            msg = (fail.attrib.get('message', '') + '\n' + (fail.text or '')).strip()
            rec['failure_tail'] = (rec['failure_tail'] + '\n' + msg)[-800:].strip()
        elif err is not None:
            rec['errors'] += 1
            msg = (err.attrib.get('message', '') + '\n' + (err.text or '')).strip()
            rec['failure_tail'] = (rec['failure_tail'] + '\n' + msg)[-800:].strip()
        elif skip is not None:
            rec['skipped'] += 1
        else:
            rec['passed'] += 1
    return per_file


def main() -> int:
    resume_failed = '--resume-failed' in sys.argv
    t0 = time.perf_counter()
    test_files = sorted(TESTS_DIR.glob('test_*.py'))
    if UPSTREAM_TEST.is_file():
        test_files.append(UPSTREAM_TEST)

    existing_receipt = None
    already_ok: dict[str, dict] = {}
    if resume_failed and RECEIPT_PATH.is_file():
        existing_receipt = json.loads(RECEIPT_PATH.read_text(encoding='utf-8'))
        for s in existing_receipt.get('suites', []):
            if s.get('ok'):
                already_ok[s['suite']] = s
        test_files = [f for f in test_files if f.relative_to(WORKTREE_ROOT).as_posix() not in already_ok]

    v8_files = [f for f in test_files if classify_group(f.name).startswith('V8_')]
    v567_files = [f for f in test_files if classify_group(f.name) in ('V7_Flagship', 'V6_Flagship', 'V5_Flagship')]
    desktop_files = [f for f in test_files if classify_group(f.name) == 'Core_CLI_MCP_Desktop' and f.name.startswith('test_desktop_')]
    core_files = [f for f in test_files if classify_group(f.name) == 'Core_CLI_MCP_Desktop' and not f.name.startswith('test_desktop_')]
    mid = len(core_files) // 2
    batches = [
        ('Batch1_V8_All', v8_files),
        ('Batch2_V5_V6_V7', v567_files),
        ('Batch3_Core_A', core_files[:mid] if not resume_failed else core_files),
        ('Batch4_Core_B', core_files[mid:] if not resume_failed else []),
        *[(f'Batch5_{df.stem}', [df]) for df in desktop_files],
    ]

    env = dict(os.environ)
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    env['PYTHONIOENCODING'] = 'utf-8'
    env['FASTMCP_CHECK_FOR_UPDATES'] = 'off'
    env['FASTMCP_SHOW_CLI_BANNER'] = 'false'

    # Run at BELOW_NORMAL priority on Windows so interactive desktop apps stay completely smooth.
    creationflags = getattr(subprocess, 'CREATE_NO_WINDOW', 0) | getattr(subprocess, 'BELOW_NORMAL_PRIORITY_CLASS', 0)

    suites: list[dict] = []
    totals = {'passed': 0, 'failed': 0, 'skipped': 0, 'errors': 0}
    by_group: dict[str, dict[str, int]] = {}
    batch_summaries: list[dict] = []

    with tempfile.TemporaryDirectory(prefix='lh-v8r41-junit-') as td:
        tmp_dir = Path(td)
        for batch_name, batch_files in batches:
            if not batch_files:
                continue
            xml_path = tmp_dir / f'{batch_name}.xml'
            st = time.perf_counter()
            proc = subprocess.run(
                [
                    sys.executable, '-B', '-X', 'utf8', '-m', 'pytest',
                    '-q', '--tb=short', '-p', 'no:cacheprovider',
                    f'--junitxml={xml_path}',
                    *[str(f) for f in batch_files],
                ],
                cwd=str(DEMO_ROOT),
                env=env,
                capture_output=True,
                text=True,
                encoding='utf-8',
                errors='replace',
                timeout=600,
                creationflags=creationflags,
            )
            batch_ms = round((time.perf_counter() - st) * 1000.0, 2)
            per_file = parse_junit_by_file(xml_path, batch_files)
            batch_passed = sum(v['passed'] for v in per_file.values())
            batch_failed = sum(v['failed'] for v in per_file.values())
            batch_errors = sum(v['errors'] for v in per_file.values())
            batch_skipped = sum(v['skipped'] for v in per_file.values())
            batch_ok = proc.returncode == 0 and batch_failed == 0 and batch_errors == 0
            batch_summaries.append({
                'batch': batch_name,
                'files_count': len(batch_files),
                'exit_code': proc.returncode,
                'ok': batch_ok,
                'passed': batch_passed,
                'failed': batch_failed,
                'errors': batch_errors,
                'skipped': batch_skipped,
                'elapsed_ms': batch_ms,
                'output_tail': ((proc.stdout or '') + '\n' + (proc.stderr or ''))[-600:] if not batch_ok else '',
            })
            print(
                f"  [{'PASS' if batch_ok else 'FAIL'}] {batch_name}: {len(batch_files)} files, "
                f"{batch_passed} passed, {batch_failed} failed, {batch_errors} errors, {batch_skipped} skipped ({batch_ms} ms)",
                flush=True,
            )

            for f in batch_files:
                rel = f.relative_to(WORKTREE_ROOT).as_posix()
                grp = classify_group(f.name)
                rec = per_file[rel]
                ok = rec['failed'] == 0 and rec['errors'] == 0 and (proc.returncode == 0 or rec['passed'] + rec['skipped'] > 0)
                for k in ('passed', 'failed', 'skipped', 'errors'):
                    totals[k] += rec[k]
                g = by_group.setdefault(grp, {'suites': 0, 'suites_passed': 0, 'passed': 0, 'failed': 0, 'skipped': 0, 'errors': 0})
                g['suites'] += 1
                if ok:
                    g['suites_passed'] += 1
                for k in ('passed', 'failed', 'skipped', 'errors'):
                    g[k] += rec[k]
                suites.append({
                    'suite': rel,
                    'group': grp,
                    'ok': ok,
                    'elapsed_ms': rec['elapsed_ms'],
                    'passed': rec['passed'],
                    'failed': rec['failed'],
                    'skipped': rec['skipped'],
                    'errors': rec['errors'],
                    'failure_tail': rec['failure_tail'],
                })

    if resume_failed and existing_receipt:
        new_by_suite = {s['suite']: s for s in suites}
        suites = [new_by_suite.get(s['suite'], s) for s in existing_receipt.get('suites', [])]
        batch_summaries = [b for b in existing_receipt.get('batches', []) if b.get('ok')] + batch_summaries
        totals = {'passed': 0, 'failed': 0, 'skipped': 0, 'errors': 0}
        by_group = {}
        for s in suites:
            for k in totals:
                totals[k] += int(s.get(k, 0))
            g = by_group.setdefault(s['group'], {'suites': 0, 'suites_passed': 0, 'passed': 0, 'failed': 0, 'skipped': 0, 'errors': 0})
            g['suites'] += 1
            if s.get('ok'):
                g['suites_passed'] += 1
            for k in totals:
                g[k] += int(s.get(k, 0))

    suites_passed = sum(1 for s in suites if s['ok'])
    all_passed = suites_passed == len(suites) and totals['failed'] == 0 and totals['errors'] == 0
    receipt = {
        'schema': 'lunheng.v8.round4_1.full-regression-receipt.v1',
        'executed_at_utc': datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z'),
        'execution_mode': 'low_memory_batched_desktop_isolated_below_normal_priority',
        'environment': {
            'os': platform.platform(),
            'machine': platform.machine(),
            'python': platform.python_version(),
        },
        'total_elapsed_ms': round((time.perf_counter() - t0) * 1000.0 + (existing_receipt.get('total_elapsed_ms', 0.0) if resume_failed and existing_receipt else 0.0), 2),
        'suites_total': len(suites),
        'suites_passed': suites_passed,
        'all_passed': all_passed,
        'totals': totals,
        'by_group': by_group,
        'batches': batch_summaries,
        'suites': suites,
    }
    RECEIPT_PATH.parent.mkdir(parents=True, exist_ok=True)
    RECEIPT_PATH.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({
        'receipt': RECEIPT_PATH.relative_to(WORKTREE_ROOT).as_posix(),
        'all_passed': all_passed,
        'suites': f'{suites_passed}/{len(suites)}',
        'totals': totals,
        'by_group': by_group,
    }, ensure_ascii=False, indent=2))
    return 0 if all_passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
