# Copyright (c) 2026 LunHeng Team. Apache-2.0.
"""终版分支全量 pytest 回归并输出精确 JUnit XML 汇总回执。"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
import xml.etree.ElementTree as ET

DEMO_ROOT = Path(__file__).resolve().parents[1]


def run_regression(output: Path) -> dict:
    output.parent.mkdir(parents=True, exist_ok=True)
    xml_path = output.parent / 'v8_final_regression_junit.xml'
    log_path = output.parent / 'v8_final_regression_console.log'
    import os
    import shutil
    import tempfile
    local_base = DEMO_ROOT / '.local'
    local_base.mkdir(exist_ok=True)
    tmp_base = Path(tempfile.mkdtemp(prefix='.pytest-tmp', dir=str(local_base)))
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', PYTHONIOENCODING='utf-8',
               TEMP=str(tmp_base), TMP=str(tmp_base))
    # 全量运行 prototype/tests（与历史 112 套件同口径），工具链新增测试单独由门禁单测覆盖
    targets = ['prototype/tests']
    cmd = [sys.executable, '-B', '-m', 'pytest', '-q', '-p', 'no:cacheprovider', f'--junitxml={xml_path}', *targets]
    try:
        with log_path.open('w', encoding='utf-8') as lf:
            proc = subprocess.run(cmd, cwd=str(DEMO_ROOT), env=env, stdout=lf, stderr=subprocess.STDOUT, timeout=3600)
    finally:
        shutil.rmtree(tmp_base, ignore_errors=True)

    root = ET.parse(xml_path).getroot()
    suites = list(root.iter('testsuite'))
    total = sum(int(s.get('tests', 0)) for s in suites) if root.tag == 'testsuites' else int(root.get('tests', 0))
    failures = sum(int(s.get('failures', 0)) for s in suites) if root.tag == 'testsuites' else int(root.get('failures', 0))
    errors = sum(int(s.get('errors', 0)) for s in suites) if root.tag == 'testsuites' else int(root.get('errors', 0))
    skipped = sum(int(s.get('skipped', 0)) for s in suites) if root.tag == 'testsuites' else int(root.get('skipped', 0))
    failed_ids = []
    for case in root.iter('testcase'):
        if case.find('failure') is not None or case.find('error') is not None:
            failed_ids.append(f"{case.get('classname', '')}::{case.get('name', '')}")

    rep = {
        'schema': 'lunheng.v8-final-regression-receipt.v1',
        'generated_at_utc': datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z'),
        'command': cmd,
        'exit_code': proc.returncode,
        'tests_total': total, 'tests_passed': total - failures - errors - skipped,
        'failures': failures, 'errors': errors, 'skipped': skipped,
        'failed_test_ids': failed_ids[:200],
        'passed_zero_failures': proc.returncode == 0 and failures == 0 and errors == 0,
        'console_log': str(log_path.relative_to(DEMO_ROOT.parent)),
    }
    output.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding='utf-8')
    xml_path.unlink(missing_ok=True)

    metrics_path = output.parent / 'v8_final_metrics_summary.json'
    metrics = json.loads(metrics_path.read_text(encoding='utf-8')) if metrics_path.is_file() else {}
    metrics['final_verification'] = {k: rep[k] for k in ('tests_total', 'tests_passed', 'failures', 'errors', 'skipped', 'passed_zero_failures')}
    metrics['final_verification']['receipt_path'] = str(output.relative_to(DEMO_ROOT.parent)).replace('\\', '/')
    metrics_path.write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding='utf-8')
    return rep


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, default=DEMO_ROOT / 'evidence' / 'final' / 'v8_final_regression_receipt.json')
    args = parser.parse_args()
    r = run_regression(args.output)
    print(json.dumps({k: r[k] for k in ('exit_code', 'tests_total', 'tests_passed', 'failures', 'errors', 'skipped', 'passed_zero_failures')}, ensure_ascii=False, indent=2))
    sys.exit(0 if r['passed_zero_failures'] else 1)
