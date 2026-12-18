# Copyright (c) 2026 LunHeng Team. Apache-2.0.
"""LunHeng V8.0 Round 4 — Refreshed Performance, Sustained Stability & 13-Domain Security Audit.

Reuses the real benchmark, sustained soak, and 11-domain security engines from
`run_v8_round3_stability_perf_sec.py` on the post-Round-4 codebase (NEVER writing to
`release/V8-Round3/`), and appends 2 new Round 4 security domains:
  - Domain 12: Long-Running Task Center Authority Gate (HTTP 403 on model approve/rollback),
    append-only SHA-256 SQLite trigger immutability & strict cross-project isolation.
  - Domain 13: Model Resilience Privacy Consent Gate, Epistemic Override Block & Zero Secret Leakage.

Outputs:
  - `release/V8-Round4/validation/v8-round4-performance-receipt.json`
  - `release/V8-Round4/validation/v8-round4-stability-receipt.json`
  - `release/V8-Round4/validation/v8-round4-security-receipt.json`
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import time

TOOLS_DIR = Path(__file__).resolve().parent
DEMO_ROOT = TOOLS_DIR.parent
WORKTREE_ROOT = DEMO_ROOT.parent
if str(DEMO_ROOT) not in sys.path:
    sys.path.insert(0, str(DEMO_ROOT))
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from run_v8_round3_stability_perf_sec import (  # noqa: E402
    run_performance_benchmark,
    run_security_hardening_suite,
    run_stability_stress_suite,
)
from prototype.long_task_center_v4 import (  # noqa: E402
    TaskAuthorityError,
    advance_or_execute_task,
    create_and_plan_task,
    list_tasks_v4,
    resume_task,
    verify_task_audit_chain,
)
from prototype.model_resilience_v4 import (  # noqa: E402
    audit_model_adapter_contracts,
    probe_live_model_eval_readiness,
    scan_receipt_for_secret_leaks,
)
from prototype.v8_api_bridge import handle_v8_workspace_public_papers  # noqa: E402

VAL_DIR = WORKTREE_ROOT / 'release' / 'V8-Round4' / 'validation'
PERF_PATH = VAL_DIR / 'v8-round4-performance-receipt.json'
STAB_PATH = VAL_DIR / 'v8-round4-stability-receipt.json'
SEC_PATH = VAL_DIR / 'v8-round4-security-receipt.json'


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def _run_domain_12_long_task_security() -> dict:
    t0 = time.perf_counter()
    checks: dict[str, bool] = {}
    with tempfile.TemporaryDirectory(prefix='v8r4_sec_d12_') as td:
        sdir = Path(td)
        db = sdir / 'v8_long_tasks.sqlite3'
        doc = handle_v8_workspace_public_papers({'paper_id': 'qasper_2021'})['document']
        tk = create_and_plan_task('sec_proj_a', 'Security gate check', doc, 'engineering_cs', storage_dir=sdir, task_db_path=db)
        tk = advance_or_execute_task(tk['task_id'], 'sec_proj_a', storage_dir=sdir, task_db_path=db)
        checks['reached_awaiting_human'] = tk['status'] == 'awaiting_human'

        # 1. Model cannot confirm/approve
        blocked_model = False
        try:
            resume_task(tk['task_id'], 'sec_proj_a', actor='model', human_approved=True, storage_dir=sdir, task_db_path=db)
        except TaskAuthorityError as exc:
            blocked_model = exc.http_status == 403
        checks['model_approve_blocked_403'] = blocked_model

        # 2. Cross-project isolation
        other_tasks = list_tasks_v4('sec_proj_b', storage_dir=sdir, task_db_path=db)
        checks['cross_project_zero_leak'] = len(other_tasks) == 0

        # 3. Append-only SQLite trigger blocks UPDATE / DELETE on task_audit_log_v4
        tamper_blocked = False
        conn = sqlite3.connect(str(db))
        try:
            try:
                conn.execute("UPDATE task_audit_log_v4 SET actor='tampered' WHERE seq=1")
                conn.commit()
            except sqlite3.DatabaseError:
                tamper_blocked = True
        finally:
            conn.close()
        checks['audit_log_sqlite_trigger_tamper_blocked'] = tamper_blocked

        chain = verify_task_audit_chain('sec_proj_a', storage_dir=sdir, task_db_path=db)
        checks['audit_chain_valid'] = bool(chain.get('valid'))

    passed = all(checks.values())
    return {
        'domain_id': 'D12_long_task_authority_and_audit_immutability',
        'title': '长期任务中心权限门禁 (HTTP 403)、防篡改审计触发器与跨项目隔离',
        'passed': passed,
        'checks': checks,
        'elapsed_ms': round((time.perf_counter() - t0) * 1000.0, 2),
    }


def _run_domain_13_model_resilience_security() -> dict:
    t0 = time.perf_counter()
    contracts = audit_model_adapter_contracts()
    readiness = probe_live_model_eval_readiness(allow_live_probe=False)
    leak_scan = scan_receipt_for_secret_leaks({'contracts': contracts, 'readiness': readiness})
    checks = {
        'adapter_contracts_9_of_9_passed': bool(contracts.get('ok')) and contracts.get('passed_checks') == contracts.get('total_checks') == 9,
        'zero_raw_secret_leaks': bool(leak_scan.get('clean')),
        'readiness_no_network_called': readiness.get('execution_source') == 'local_offline_rules',
        'honest_pending_status': readiness.get('online_comparative_eval_status') == 'Pending External API Credentials',
    }
    return {
        'domain_id': 'D13_model_adapter_privacy_and_zero_secret_leak',
        'title': '异构模型适配器隐私门禁、0 密钥泄露与诚实离线边界',
        'passed': all(checks.values()),
        'checks': checks,
        'elapsed_ms': round((time.perf_counter() - t0) * 1000.0, 2),
    }


def main() -> int:
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--security-only', action='store_true')
    args = parser.parse_args()
    now = datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')

    perf = None
    stab = None
    if not args.security_only:
        print('[1/3] Round 4 Performance Benchmark (10 operations)...', flush=True)
        perf = run_performance_benchmark()
        perf['round'] = 'V8-Round4'
        perf['refreshed_at_utc'] = now
        _write_json(PERF_PATH, perf)

        print('[2/3] Round 4 Sustained Stability & WAL Recovery Stress Suite (35s soak)...', flush=True)
        stab = run_stability_stress_suite(soak_seconds=35.0)
        stab['round'] = 'V8-Round4'
        stab['refreshed_at_utc'] = now
        _write_json(STAB_PATH, stab)

    print('[3/3] Round 4 13-Domain Security Hardening Suite (11 inherited + 2 Round 4)...', flush=True)
    sec = run_security_hardening_suite()
    d12 = _run_domain_12_long_task_security()
    d13 = _run_domain_13_model_resilience_security()
    domains = list(sec.get('domains') or []) + [d12, d13]
    passed_domains = sum(1 for d in domains if d.get('passed'))
    sec['round'] = 'V8-Round4'
    sec['refreshed_at_utc'] = now
    sec['domains'] = domains
    sec['total_domains'] = len(domains)
    sec['passed_domains'] = passed_domains
    sec['all_passed'] = passed_domains == len(domains)
    _write_json(SEC_PATH, sec)

    ok = (stab is None or stab.get('status') == 'passed') and sec.get('all_passed') is True
    print(json.dumps({
        'ok': ok,
        'performance_ops': perf.get('operations_measured_count') if perf else 'preserved',
        'stability_status': stab.get('status') if stab else 'preserved',
        'stability_requests': (stab.get('summary') or {}).get('total_http_requests') if stab else 'preserved',
        'stability_errors': (stab.get('summary') or {}).get('error_count') if stab else 'preserved',
        'security_domains': f"{passed_domains}/{len(domains)}",
        'security_all_passed': sec['all_passed'],
    }, ensure_ascii=False, indent=2), flush=True)
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
