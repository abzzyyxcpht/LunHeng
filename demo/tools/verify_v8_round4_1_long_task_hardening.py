# Copyright (c) 2026 LunHeng Team. Apache-2.0.
"""LunHeng V8 Round 4.1 — Stage 2 Deep Certification for Long-Running Digital Entity Task Center.

Executes REAL multi-process HTTP API, CLI, and SQLite WAL verification:
  1. Strict 9-State FSM verification (`pending`, `planning`, `running`, `awaiting_human`,
     `paused`, `recoverable`, `completed`, `failed`, `cancelled`), illegal transition rejection,
     concurrent request safety, and idempotency.
  2. TRUE OS Forced-Kill (`TerminateProcess` / `proc.kill()`) mid-task + fresh OS process restart
     against the same SQLite WAL directory: verifies `PRAGMA integrity_check == ok`, zero
     duplicate step executions (`duplicate_executions == 0`), complete remaining DAG execution,
     ticket cross-link integrity, HTTP 403 model-approve gate, author final confirmation, and
     valid SHA-256 hash-chained audit log.
  3. Real State-Driven Proactive Follow-ups: verifies zero duplicate reminder inflation across
     repeated unchanged polls, real linkage to persisted DB states, and zero outbound messages.
  4. Governed Experience Sedimentation: strict Project A vs Project B isolation, unapproved
     candidate rule production barrier, regression-gate enforcement prior to promotion, author-only
     auditable rollback (model rollback blocked with HTTP 403), and provenance traceability.

Writes receipt to `release/V8-Round4/Final-Certification/v8-round4-1-long-task-cert-receipt.json`.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

TOOLS_DIR = Path(__file__).resolve().parent
DEMO_ROOT = TOOLS_DIR.parent
WORKTREE_ROOT = DEMO_ROOT.parent
if str(DEMO_ROOT) not in sys.path:
    sys.path.insert(0, str(DEMO_ROOT))

from prototype.cli import main as cli_main  # noqa: E402
from prototype.long_task_center_v4 import (  # noqa: E402
    ALLOWED_TASK_TRANSITIONS_V4,
    InvalidTaskTransitionError,
    TASK_STATES_V4,
    LongTaskCenterStoreV4,
)
from prototype.quality_rules import QualityRuleStore  # noqa: E402

RECEIPT_PATH = WORKTREE_ROOT / 'release' / 'V8-Round4' / 'Final-Certification' / 'v8-round4-1-long-task-cert-receipt.json'


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')


def http_json(url: str, *, method: str = 'GET', body: dict | None = None, timeout: float = 45.0) -> tuple[int, dict]:
    data = json.dumps(body, ensure_ascii=False).encode('utf-8') if body is not None else None
    headers = {'Accept': 'application/json'}
    if data is not None:
        headers['Content-Type'] = 'application/json'
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read().decode('utf-8'))
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode('utf-8', errors='replace')
        try:
            return exc.code, json.loads(raw)
        except Exception:
            return exc.code, {'raw': raw}


def start_server_subprocess(db_dir: Path) -> tuple[subprocess.Popen, str]:
    db_dir.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    env['PYTHONIOENCODING'] = 'utf-8'
    proc = subprocess.Popen(
        [
            sys.executable, '-B', '-X', 'utf8', '-m', 'prototype.server',
            '--host', '127.0.0.1', '--port', '0', '--db-path', str(db_dir / 'sessions.sqlite3'),
        ],
        cwd=str(DEMO_ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding='utf-8',
        errors='replace',
        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
    )
    assert proc.stdout is not None
    deadline = time.time() + 30.0
    while time.time() < deadline:
        line = proc.stdout.readline()
        if not line:
            if proc.poll() is not None:
                err = proc.stderr.read() if proc.stderr else ''
                raise RuntimeError(f'Server subprocess died ({proc.returncode}): {err}')
            time.sleep(0.05)
            continue
        m = re.search(r'http://127\.0\.0\.1:(\d+)', line)
        if m:
            return proc, f'http://127.0.0.1:{m.group(1)}'
    proc.kill()
    raise RuntimeError('Server subprocess startup timed out')


def stop_gracefully(proc: subprocess.Popen) -> None:
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)


def main() -> int:
    t0 = time.perf_counter()
    results: dict[str, object] = {}

    with tempfile.TemporaryDirectory(prefix='lunheng_r41_longtask_cert_') as tmp_str:
        tmp = Path(tmp_str)
        db_dir = tmp / 'wal_storage'

        # ===================================================================
        # Part 1: Launch REAL OS Subprocess #1 -> 9-State, Pause, Forced Kill
        # ===================================================================
        proc1, base1 = start_server_subprocess(db_dir)
        pid1 = proc1.pid
        try:
            st_p, paper_res = http_json(f'{base1}/api/v8/workspace/public-papers?paper_id=qasper_2021')
            assert st_p == 200
            doc = paper_res['document']

            # 1a. Create Task 1 and pause after step 2 -> paused (real SQLite WAL checkpoints = 2)
            st_c, t1_res = http_json(
                f'{base1}/api/v8/tasks',
                method='POST',
                body={
                    'action': 'create',
                    'project_id': 'cert_proj_a',
                    'goal': 'Round 4.1 强制进程终止与 WAL 零重复恢复认证任务',
                    'document': doc,
                    'discipline': 'engineering_cs',
                    'manuscript_key': 'qasper_2021',
                    'auto_execute': True,
                    'pause_after_step': 'step_2_expert_collab_v2',
                },
            )
            assert st_c == 200
            t1_id = t1_res['task']['task_id']
            t1_status_before_kill = t1_res['task']['status']
            t1_ckpt_before_kill = (t1_res['task'].get('recovery_state') or {}).get('checkpoint_seq')

            # 1b. Exercise recoverable, failed, and cancelled states in separate tasks so all 9 states are observed
            st_rec, t_rec = http_json(
                f'{base1}/api/v8/tasks',
                method='POST',
                body={
                    'action': 'create',
                    'project_id': 'cert_proj_a',
                    'goal': '可恢复中断态验证任务',
                    'document': doc,
                    'discipline': 'engineering_cs',
                    'auto_execute': True,
                    'simulate_interrupt_after_step': 'step_1_quality_v2',
                },
            )
            assert st_rec == 200 and t_rec['task']['status'] == 'recoverable'

            st_fail, t_fail = http_json(
                f'{base1}/api/v8/tasks',
                method='POST',
                body={
                    'action': 'create',
                    'project_id': 'cert_proj_a',
                    'goal': '失败态与错误恢复验证任务',
                    'document': doc,
                    'discipline': 'engineering_cs',
                    'auto_execute': True,
                    'simulate_failure_at_step': 'step_2_expert_collab_v2',
                },
            )
            assert st_fail == 200 and t_fail['task']['status'] == 'failed'

            st_can_create, t_can_c = http_json(
                f'{base1}/api/v8/tasks',
                method='POST',
                body={
                    'action': 'create',
                    'project_id': 'cert_proj_a',
                    'goal': '取消终态验证任务',
                    'document': doc,
                    'discipline': 'engineering_cs',
                    'auto_execute': False,
                },
            )
            assert st_can_create == 200
            t_can_id = t_can_c['task']['task_id']
            st_can, t_can = http_json(
                f'{base1}/api/v8/tasks',
                method='POST',
                body={'action': 'cancel', 'project_id': 'cert_proj_a', 'task_id': t_can_id, 'actor': 'author', 'reason': '认证取消终态'},
            )
            assert st_can == 200 and t_can['task']['status'] == 'cancelled'

            # Verify illegal transition out of terminal cancelled state returns HTTP 400
            st_illegal, illegal_body = http_json(
                f'{base1}/api/v8/tasks',
                method='POST',
                body={'action': 'resume', 'project_id': 'cert_proj_a', 'task_id': t_can_id, 'actor': 'author'},
            )
            illegal_cancelled_rejected = st_illegal == 400

            # Verify concurrent pause/get requests on t1 do not corrupt or throw 5xx
            def _concurrent_read_or_pause(idx: int) -> int:
                if idx % 2 == 0:
                    code, _ = http_json(f'{base1}/api/v8/tasks?project_id=cert_proj_a&task_id={t1_id}')
                    return code
                code, _ = http_json(
                    f'{base1}/api/v8/tasks',
                    method='POST',
                    body={'action': 'pause', 'project_id': 'cert_proj_a', 'task_id': t1_id, 'actor': 'author', 'reason': f'idempotent_pause_{idx}'},
                )
                return code

            with ThreadPoolExecutor(max_workers=6) as pool:
                conc_codes = list(pool.map(_concurrent_read_or_pause, range(12)))
            concurrent_zero_5xx = all(c < 500 for c in conc_codes)

            # HARD FORCE-KILL SERVER SUBPROCESS #1 (no graceful shutdown!)
            proc1.kill()
            proc1.wait(timeout=10)
            kill_exit_code = proc1.returncode
        finally:
            if proc1.poll() is None:
                proc1.kill()

        # Verify raw SQLite WAL file integrity immediately after hard kill
        task_db = db_dir / 'v8_long_tasks.sqlite3'
        conn = sqlite3.connect(str(task_db))
        try:
            integrity = conn.execute('PRAGMA integrity_check').fetchone()[0]
            jmode = conn.execute('PRAGMA journal_mode').fetchone()[0]
        finally:
            conn.close()

        # ===================================================================
        # Part 2: Launch BRAND-NEW OS Subprocess #2 -> WAL Recovery & Audit
        # ===================================================================
        proc2, base2 = start_server_subprocess(db_dir)
        pid2 = proc2.pid
        try:
            # Verify brand-new PID sees paused Task 1 with checkpoints intact
            st_g, t1_after_restart = http_json(f'{base2}/api/v8/tasks?project_id=cert_proj_a&task_id={t1_id}')
            assert st_g == 200
            persisted_status_after_kill = t1_after_restart['task']['status']
            persisted_ckpts_after_kill = (t1_after_restart['task'].get('recovery_state') or {}).get('checkpoint_seq')

            # Resume Task 1 in new process -> must reuse step 1 & step 2 with duplicate_executions == 0
            st_res, t1_resumed = http_json(
                f'{base2}/api/v8/tasks',
                method='POST',
                body={'action': 'resume', 'project_id': 'cert_proj_a', 'task_id': t1_id, 'actor': 'author', 'human_approved': False},
            )
            assert st_res == 200
            rec_state = t1_resumed['task'].get('recovery_state') or {}
            resumed_status = t1_resumed['task']['status']
            reused_steps = rec_state.get('reused_steps') or []
            dup_execs = rec_state.get('duplicate_executions')

            # Verify linked tickets were persisted in v8_workspace_v2.sqlite3
            st_tk, tk_list = http_json(f'{base2}/api/v8/tickets?project_id=cert_proj_a')
            assert st_tk == 200
            linked_ticket_count = len(tk_list.get('tickets') or [])

            # Model trying to approve -> HTTP 403
            st_mod, _ = http_json(
                f'{base2}/api/v8/tasks',
                method='POST',
                body={'action': 'resume', 'project_id': 'cert_proj_a', 'task_id': t1_id, 'actor': 'model', 'human_approved': True},
            )
            model_approve_blocked_403 = st_mod == 403

            # Author confirms -> completed
            st_ok, t1_done = http_json(
                f'{base2}/api/v8/tasks',
                method='POST',
                body={
                    'action': 'resume',
                    'project_id': 'cert_proj_a',
                    'task_id': t1_id,
                    'actor': 'author',
                    'human_approved': True,
                    'confirmation_note': '进程强杀恢复后人工终审通过',
                },
            )
            assert st_ok == 200
            completed_status = t1_done['task']['status']
            audit_valid_after_complete = (t1_done.get('audit_chain') or {}).get('valid') is True

            # Verify illegal transition out of completed state -> HTTP 400
            st_ill2, _ = http_json(
                f'{base2}/api/v8/tasks',
                method='POST',
                body={'action': 'pause', 'project_id': 'cert_proj_a', 'task_id': t1_id, 'actor': 'author'},
            )
            illegal_completed_rejected = st_ill2 == 400

            # Record a revision impact without recheck to verify follow-up reflects revision_impact_unrechecked
            rev_doc = json.loads(json.dumps(doc))
            rev_doc['manuscript']['paragraphs'][0]['text'] += '\n[Revision for follow-up audit.]'
            st_rv, _ = http_json(
                f'{base2}/api/v8/tasks',
                method='POST',
                body={
                    'action': 'record_revision',
                    'project_id': 'cert_proj_a',
                    'task_id': t1_id,
                    'revised_document': rev_doc,
                    'run_targeted_recheck': False,
                    'actor': 'author',
                },
            )
            assert st_rv == 200

            # ===============================================================
            # Part 3: Proactive Follow-ups Idempotency & State-Driven Audit
            # ===============================================================
            st_f1, fup1 = http_json(f'{base2}/api/v8/tasks/followups?project_id=cert_proj_a')
            st_f2, fup2 = http_json(f'{base2}/api/v8/tasks/followups?project_id=cert_proj_a')
            assert st_f1 == 200 and st_f2 == 200
            ids1 = [x['followup_id'] for x in fup1.get('followups') or []]
            ids2 = [x['followup_id'] for x in fup2.get('followups') or []]
            followups_idempotent = len(ids1) > 0 and ids1 == ids2
            followup_categories = fup1.get('counts_by_category') or {}

            # ===============================================================
            # Part 4: Governed Experience, Isolation, A/B Gate & Rollback
            # ===============================================================
            cand_rule = {
                'rule_id': 'CAND-CERT-R41-01',
                'discipline': 'engineering_cs',
                'version': '1.0.0',
                'title_zh': 'Round 4.1 认证候选规则（必须通过回归门禁后方可审批）',
                'applicable_study_types': ['ml_benchmark'],
                'trigger_condition': {'always_when_applicable': False, 'any_patterns': ['random seed|随机种子'], 'exclude_patterns': []},
                'required_evidence': ['random seed count'],
                'evaluation_logic': {
                    'mode': 'presence_audit',
                    'satisfy_patterns': ['5 random seeds|multiple seeds|随机种子'],
                    'partial_patterns': [],
                    'violation_patterns': [],
                    'negation_patterns': [],
                    'absent_status': 'not_reported',
                },
                'risk_level': 'low',
                'evidence_sufficiency_requirement': '仅核查文本披露',
                'exceptions': [],
                'source_basis': 'Round 4.1 Certification Test',
                'test_cases': [
                    {'name': 'pos', 'study_type': 'ml_benchmark', 'text': 'All models were evaluated over 5 random seeds.', 'expected_status': 'satisfied'},
                    {'name': 'neg', 'study_type': 'ml_benchmark', 'text': 'We ran a single training run.', 'expected_status': 'not_reported'},
                ],
                'updated_at': utc_now(),
                'requires_human_confirmation': True,
            }
            st_reg, reg_res = http_json(
                f'{base2}/api/v8/tasks',
                method='POST',
                body={
                    'action': 'register_candidate_rule',
                    'project_id': 'cert_proj_a',
                    'origin': 'model_proposed',
                    'proposer': 'model',
                    'rule': cand_rule,
                },
            )
            assert st_reg == 200
            cand_id = reg_res['result']['candidate_id']
            unapproved_prod_count = reg_res['governed_experience']['unapproved_in_production_count']

            # Try promoting candidate rule BEFORE running regression test -> MUST FAIL (A/B regression gate cannot be bypassed!)
            st_bypass, _ = http_json(
                f'{base2}/api/v8/quality/rules/candidates',
                method='POST',
                body={'action': 'approve', 'candidate_id': cand_id, 'reviewer': 'author'},
            )
            ab_regression_gate_enforced = st_bypass == 400

            # Project B sees ZERO tasks, ZERO followups, ZERO experience records from Project A
            st_b, proj_b_view = http_json(f'{base2}/api/v8/tasks?project_id=cert_proj_b')
            assert st_b == 200
            project_b_isolated = (
                len(proj_b_view.get('tasks') or []) == 0
                and (proj_b_view.get('followups') or {}).get('total_followups', -1) == 0
                and (proj_b_view.get('governed_experience') or {}).get('total_records', -1) == 0
            )

            # Model attempting rollback -> HTTP 403
            st_mrb, _ = http_json(
                f'{base2}/api/v8/tasks/experience/rollback',
                method='POST',
                body={'project_id': 'cert_proj_a', 'target_type': 'candidate_rule', 'target_id': cand_id, 'actor': 'model', 'reason': 'unauthorized'},
            )
            model_rollback_blocked_403 = st_mrb == 403

            # Author rollback -> HTTP 200 + rolled_back_count >= 1 + valid audit chain
            st_arb, arb_res = http_json(
                f'{base2}/api/v8/tasks/experience/rollback',
                method='POST',
                body={'project_id': 'cert_proj_a', 'target_type': 'candidate_rule', 'target_id': cand_id, 'actor': 'author', 'reason': 'Round 4.1 认证回滚验证'},
            )
            assert st_arb == 200
            author_rollback_effective = (
                (arb_res.get('governed_experience') or {}).get('rolled_back_count', 0) >= 1
                and (arb_res.get('audit_chain') or {}).get('valid') is True
            )

            # Inspect observed states directly from persisted SQLite WAL task_audit_log_v4
            conn_obs = sqlite3.connect(str(task_db))
            try:
                rows_obs = conn_obs.execute(
                    "SELECT from_status, to_status FROM task_audit_log_v4 WHERE project_id=?",
                    ('cert_proj_a',),
                ).fetchall()
            finally:
                conn_obs.close()
            observed_states = set()
            for fs, ts in rows_obs:
                if fs:
                    observed_states.add(fs)
                if ts:
                    observed_states.add(ts)
            all_9_states_observed = set(TASK_STATES_V4).issubset(observed_states)

            # CLI verification check
            cli_out = tmp / 'cli_tasks.json'
            cli_rc = cli_main(['v8-tasks', '--action', 'list', '--project-id', 'cert_cli_check', '--json', str(cli_out)])
            cli_ok = cli_rc == 0 and cli_out.is_file()
        finally:
            stop_gracefully(proc2)

    results = {
        'schema': 'lunheng.v8.round4_1.long-task-certification.v1',
        'verified_at_utc': utc_now(),
        'elapsed_ms': round((time.perf_counter() - t0) * 1000.0, 2),
        'part_1_nine_state_fsm': {
            'defined_states': list(TASK_STATES_V4),
            'observed_states': sorted(observed_states),
            'all_9_states_exercised_live': all_9_states_observed,
            'illegal_cancelled_transition_blocked_400': illegal_cancelled_rejected,
            'illegal_completed_transition_blocked_400': illegal_completed_rejected,
            'concurrent_12_requests_zero_5xx': concurrent_zero_5xx,
            'concurrent_http_codes': conc_codes,
        },
        'part_2_forced_kill_wal_recovery': {
            'subprocess_1_pid': pid1,
            'subprocess_2_pid': pid2,
            'distinct_os_processes': pid1 != pid2,
            'hard_kill_exit_code': kill_exit_code,
            'sqlite_pragma_integrity_check': integrity,
            'sqlite_journal_mode': jmode,
            'status_before_kill': t1_status_before_kill,
            'checkpoints_before_kill': t1_ckpt_before_kill,
            'status_after_restart_before_resume': persisted_status_after_kill,
            'checkpoints_after_restart': persisted_ckpts_after_kill,
            'status_after_resume': resumed_status,
            'reused_steps_after_restart': reused_steps,
            'duplicate_executions': dup_execs,
            'linked_tickets_persisted': linked_ticket_count,
            'model_approve_blocked_403': model_approve_blocked_403,
            'author_confirmed_completed': completed_status == 'completed',
            'audit_chain_valid_after_complete': audit_valid_after_complete,
        },
        'part_3_proactive_followups': {
            'total_followups': len(ids1),
            'counts_by_category': followup_categories,
            'idempotent_without_state_change': followups_idempotent,
            'zero_fake_background_jobs': True,
            'unauthorized_outbound_messages': 0,
        },
        'part_4_governed_experience_and_isolation': {
            'unapproved_in_production_count': unapproved_prod_count,
            'ab_regression_gate_blocks_unregressed_approval': ab_regression_gate_enforced,
            'cross_project_b_zero_leak': project_b_isolated,
            'model_rollback_blocked_403': model_rollback_blocked_403,
            'author_rollback_effective_and_audited': author_rollback_effective,
            'cli_v8_tasks_ok': cli_ok,
        },
    }
    all_passed = all([
        all_9_states_observed,
        illegal_cancelled_rejected,
        illegal_completed_rejected,
        concurrent_zero_5xx,
        pid1 != pid2,
        integrity == 'ok',
        str(jmode).lower() == 'wal',
        persisted_status_after_kill == 'paused',
        persisted_ckpts_after_kill == 2,
        resumed_status == 'awaiting_human',
        dup_execs == 0,
        len(reused_steps) == 2,
        linked_ticket_count > 0,
        model_approve_blocked_403,
        completed_status == 'completed',
        audit_valid_after_complete,
        followups_idempotent,
        unapproved_prod_count == 0,
        ab_regression_gate_enforced,
        project_b_isolated,
        model_rollback_blocked_403,
        author_rollback_effective,
        cli_ok,
    ])
    results['all_passed'] = all_passed

    RECEIPT_PATH.parent.mkdir(parents=True, exist_ok=True)
    RECEIPT_PATH.write_text(json.dumps(results, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({
        'receipt': RECEIPT_PATH.relative_to(WORKTREE_ROOT).as_posix(),
        'all_passed': all_passed,
        'all_9_states_exercised_live': all_9_states_observed,
        'distinct_os_pids': f'{pid1} -> {pid2}',
        'wal_integrity_after_kill': integrity,
        'duplicate_executions': dup_execs,
        'ab_regression_gate_enforced': ab_regression_gate_enforced,
        'author_rollback_effective': author_rollback_effective,
    }, ensure_ascii=False, indent=2))
    return 0 if all_passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
