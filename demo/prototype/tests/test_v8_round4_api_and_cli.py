# Copyright (c) 2026 LunHeng Team. Apache-2.0.
"""End-to-end HTTP API & CLI integration tests for LunHeng V8.0 Round 4."""
from __future__ import annotations

import json
from pathlib import Path
import threading
import urllib.error
import urllib.request

from prototype.cli import main as cli_main
from prototype.server import create_server


def _http_json(url: str, *, method: str = 'GET', body: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(body, ensure_ascii=False).encode('utf-8') if body is not None else None
    headers = {'Accept': 'application/json'}
    if data is not None:
        headers['Content-Type'] = 'application/json'
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, json.loads(resp.read().decode('utf-8'))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode('utf-8'))


def test_v8_round4_http_long_task_lifecycle_isolation_and_gates(tmp_path: Path) -> None:
    server = create_server(0, 'offline-rules', db_path=tmp_path / 'sessions.sqlite3')
    base = f'http://127.0.0.1:{server.server_port}'
    th = threading.Thread(target=server.serve_forever, daemon=True)
    th.start()
    try:
        st, paper = _http_json(f'{base}/api/v8/workspace/public-papers?paper_id=qasper_2021')
        assert st == 200
        doc = paper['document']

        # Create + simulate interrupt -> recoverable
        st, created = _http_json(
            f'{base}/api/v8/tasks',
            method='POST',
            body={
                'action': 'create',
                'project_id': 'proj_alpha',
                'goal': 'Alpha 项目长期质检任务',
                'document': doc,
                'discipline': 'engineering_cs',
                'manuscript_key': 'qasper_2021',
                'auto_execute': True,
                'simulate_interrupt_after_step': 'step_2_expert_collab_v2',
            },
        )
        assert st == 200
        task_id = created['task']['task_id']
        assert created['task']['status'] == 'recoverable'
        assert created['audit_chain']['valid'] is True

        # Follow-ups strictly reflect persisted recoverable task
        st, fup = _http_json(f'{base}/api/v8/tasks/followups?project_id=proj_alpha')
        assert st == 200
        assert fup['total_followups'] >= 1
        assert any(item['target_id'] == task_id for item in fup['followups'])

        # Cross-project isolation: proj_beta sees 0 tasks & 0 follow-ups from proj_alpha
        st, beta_list = _http_json(f'{base}/api/v8/tasks?project_id=proj_beta')
        assert st == 200
        assert beta_list['tasks'] == []
        assert beta_list['followups']['total_followups'] == 0

        # Resume from WAL -> awaiting_human with 0 duplicate executions
        st, resumed = _http_json(
            f'{base}/api/v8/tasks',
            method='POST',
            body={
                'action': 'resume',
                'project_id': 'proj_alpha',
                'task_id': task_id,
                'actor': 'author',
                'human_approved': False,
            },
        )
        assert st == 200
        assert resumed['task']['status'] == 'awaiting_human'
        assert resumed['task']['recovery_state']['duplicate_executions'] == 0

        # Model attempting to approve/complete MUST return HTTP 403
        st, denied = _http_json(
            f'{base}/api/v8/tasks',
            method='POST',
            body={
                'action': 'resume',
                'project_id': 'proj_alpha',
                'task_id': task_id,
                'actor': 'model',
                'human_approved': True,
            },
        )
        assert st == 403
        assert 'code' in denied

        # Author confirms -> completed
        st, done = _http_json(
            f'{base}/api/v8/tasks',
            method='POST',
            body={
                'action': 'resume',
                'project_id': 'proj_alpha',
                'task_id': task_id,
                'actor': 'author',
                'human_approved': True,
                'confirmation_note': '作者人工核对完成',
            },
        )
        assert st == 200
        assert done['task']['status'] == 'completed'
        assert done['audit_chain']['valid'] is True

        # Register candidate rule in proj_alpha, block model rollback (403), allow author rollback (200)
        st, reg = _http_json(
            f'{base}/api/v8/tasks',
            method='POST',
            body={
                'action': 'register_candidate_rule',
                'project_id': 'proj_alpha',
                'origin': 'model_proposed',
                'proposer': 'model',
                'rule': {
                    'rule_id': 'CAND-API-TEST-01',
                    'discipline': 'engineering_cs',
                    'version': '1.0.0',
                    'title_zh': 'API 候选规则隔离测试',
                    'applicable_study_types': ['ml_benchmark'],
                    'trigger_condition': {'always_when_applicable': False, 'any_patterns': ['seed'], 'exclude_patterns': []},
                    'required_evidence': ['random seed'],
                    'evaluation_logic': {
                        'mode': 'presence_audit',
                        'satisfy_patterns': ['seed'],
                        'partial_patterns': [],
                        'violation_patterns': [],
                        'negation_patterns': [],
                        'absent_status': 'not_reported',
                    },
                    'risk_level': 'low',
                    'evidence_sufficiency_requirement': '仅做披露检查',
                    'exceptions': [],
                    'source_basis': 'Test',
                    'test_cases': [
                        {'name': 'pos', 'study_type': 'ml_benchmark', 'text': 'seed 42 was fixed across 5 runs.', 'expected_status': 'satisfied'},
                        {'name': 'neg', 'study_type': 'ml_benchmark', 'text': 'Single run only.', 'expected_status': 'not_reported'},
                    ],
                    'updated_at': '2026-12-18T00:00:00Z',
                    'requires_human_confirmation': True,
                },
            },
        )
        assert st == 200
        cand_id = reg['result']['candidate_id']
        assert reg['governed_experience']['unapproved_in_production_count'] == 0

        st, rb_denied = _http_json(
            f'{base}/api/v8/tasks/experience/rollback',
            method='POST',
            body={
                'project_id': 'proj_alpha',
                'target_type': 'candidate_rule',
                'target_id': cand_id,
                'actor': 'model',
                'reason': 'forbidden model rollback',
            },
        )
        assert st == 403

        st, rb_ok = _http_json(
            f'{base}/api/v8/tasks/experience/rollback',
            method='POST',
            body={
                'project_id': 'proj_alpha',
                'target_type': 'candidate_rule',
                'target_id': cand_id,
                'actor': 'author',
                'reason': 'author rollback audit',
            },
        )
        assert st == 200
        assert rb_ok['audit_chain']['valid'] is True

        # Model resilience GET & Benchmark V4 GET endpoints
        st, mr = _http_json(f'{base}/api/v8/model-resilience')
        assert st == 200
        assert mr['live_readiness']['online_comparative_eval_status'] == 'Pending External API Credentials'

        st, b4 = _http_json(f'{base}/api/v8/benchmarks/v4')
        assert st == 200
        assert b4['benchmark_v4_available'] is True
        assert b4['benchmark_v4_receipt']['v4_combined_all']['passed_cases'] == 48
    finally:
        server.shutdown()
        server.server_close()


def test_v8_round4_cli_subcommands(tmp_path: Path, capsys) -> None:
    mr_out = tmp_path / 'mr.json'
    rc_mr = cli_main(['v8-model-eval', '--mode', 'readiness', '--json', str(mr_out)])
    assert rc_mr == 0
    mr_data = json.loads(mr_out.read_text(encoding='utf-8'))
    assert mr_data['live_readiness']['online_comparative_eval_status'] == 'Pending External API Credentials'

    tk_out = tmp_path / 'tasks.json'
    rc_tk = cli_main(['v8-tasks', '--action', 'list', '--project-id', 'cli_test_isolated_proj', '--json', str(tk_out)])
    assert rc_tk == 0
    tk_data = json.loads(tk_out.read_text(encoding='utf-8'))
    assert tk_data['audit_chain']['valid'] is True
    assert 'tasks' in tk_data
