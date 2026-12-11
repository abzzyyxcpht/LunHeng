"""Check local requirements and the isolated worker; never contact providers.

Run with .venv/Scripts/python.exe after setup.ps1. Use --require-workswarm
for full demo acceptance, or --skip-workswarm for application-only checks.
Worker discovery follows LUNHENG_WORKSWARM_PYTHON, .workswarm-venv, then the
development workspace's ../_wsenv. No virtual environment is bundled in ZIPs.
"""
import argparse
import importlib.metadata
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from prototype.jiuwen_swarm import _python, runtime_status


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    worker = parser.add_mutually_exclusive_group()
    worker.add_argument('--require-workswarm', action='store_true', help='Fail if the worker is unavailable.')
    worker.add_argument('--skip-workswarm', action='store_true', help='Check only application requirements.')
    args = parser.parse_args()
    packages, expected, issues, hints = {}, {}, [], []
    # Read the delivery's pins so this check cannot silently drift from setup.
    for line in (ROOT / 'requirements.txt').read_text(encoding='utf-8').splitlines():
        line = line.partition('#')[0].strip()
        if not line:
            continue
        name, required = line.split('==', 1)
        expected[name] = required
        try:
            packages[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            packages[name] = None
        if packages[name] != required:
            issues.append(f'{name}: expected {required}, found {packages[name] or "not installed"}')
    if not (3, 11) <= sys.version_info[:2] < (3, 14):
        issues.append('Use Python 3.11-3.13; validated on 3.13.9.')
    if issues:
        hints.append('Run .\\setup.ps1 -AppOnly, then use .venv/Scripts/python.exe for this check.')
    interpreter = _python()
    if args.skip_workswarm:
        runtime = {'available': False, 'checked': False, 'model_calls': 0}
    else:
        try:
            runtime = runtime_status(refresh=True)
        except OSError as exc:
            runtime = {'available': False, 'reason': 'Cannot launch worker: ' + type(exc).__name__, 'model_calls': 0}
        if not runtime.get('available'):
            hints.append('Run .\\setup.ps1 to install the isolated WorkSwarm environment. '
                         'If LUNHENG_WORKSWARM_PYTHON is set, correct or remove that override first. '
                         'See docs/workswarm-integration.md; --require-workswarm checks the full demo.')
    print(json.dumps({
        'python': sys.version.split()[0], 'application_python': sys.executable,
        'application_packages': packages, 'application_expected_versions': expected,
        'application_requirements_ok': not issues, 'application_issues': issues,
        'workswarm_python': str(interpreter), 'workswarm': runtime,
        'repair_hints': hints, 'provider_calls': 0,
    }, ensure_ascii=False, indent=2))
    return int(bool(issues) or (args.require_workswarm and not runtime.get('available')))


if __name__ == '__main__':
    raise SystemExit(main())
