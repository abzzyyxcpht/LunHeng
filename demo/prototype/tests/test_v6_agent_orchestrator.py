# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Comprehensive tests for V6 Tool Capability Registry, Dynamic Replanner & Control UI."""
from __future__ import annotations

from contextlib import closing
import copy
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import tempfile
import unittest
from unittest import mock

from prototype.agent_orchestrator_v6 import (
    SCHEMA as ORCHESTRATOR_SCHEMA,
    cancel_v6_task,
    create_and_run_v6_task,
    get_v6_task,
    list_v6_tasks,
    replan_v6_task,
    resolve_checkpoint,
    resume_v6_task,
)
from prototype.engine import sample_input
from prototype.ingest import ingest_document
from prototype.tool_registry import (
    SCHEMA as REGISTRY_SCHEMA,
    ToolCapabilityRegistry,
    export_manifest,
    get_default_registry,
    select_tools_for_goal,
    validate_dag,
)

DEMO_ROOT = Path(__file__).resolve().parents[2]
REAL_SOURCES = DEMO_ROOT / 'prototype' / 'data' / 'real_sources'
QASPER_MUTATED_ZIP = REAL_SOURCES / 'dev' / '2105-03011' / 'mutated.zip'
V6_JS_PATH = DEMO_ROOT / 'prototype' / 'web' / 'v6_agent_control.js'


def _load_zip_document(path: Path) -> dict:
    return ingest_document(path.name, path.read_bytes())['document']


def _make_clean_document() -> dict:
    """Build a minimal valid document with 0 confirmed findings for clean completion tests."""
    return {
        'manuscript': {
            'title': 'Clean Single-Site Experiment Study',
            'claim_scope': 'local',
            'paragraphs': [
                {
                    'id': 'P1',
                    'kind': 'heading',
                    'text': 'Abstract',
                },
                {
                    'id': 'P2',
                    'text': 'We evaluate a binary classifier on 4 held-out samples from Site-A and achieve 75.0% accuracy.',
                },
                {
                    'id': 'P3',
                    'kind': 'heading',
                    'text': 'Conclusion',
                },
                {
                    'id': 'P4',
                    'text': 'In conclusion, these results hold on the local Site-A evaluation cohort.',
                },
            ],
        },
        'experiment': {
            'train_ids': ['tr_1', 'tr_2', 'tr_3', 'tr_4'],
            'test_rows': [
                {'id': 'te_1', 'y_true': 1, 'y_pred': 1},
                {'id': 'te_2', 'y_true': 1, 'y_pred': 1},
                {'id': 'te_3', 'y_true': 0, 'y_pred': 0},
                {'id': 'te_4', 'y_true': 0, 'y_pred': 1},
            ],
            'reported_accuracy': 0.75,
            'reported_accuracy_decimals': 1,
            'sites': ['Site-A'],
        },
        'references': [],
    }


class V6AgentOrchestratorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.qasper_doc = _load_zip_document(QASPER_MUTATED_ZIP)
        cls.sample_doc = sample_input()
        cls.clean_doc = _make_clean_document()

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / 'agent_tasks.sqlite3'

    def tearDown(self) -> None:
        self._tmp.cleanup()

    # -------------------------------------------------------------------------
    # 1. Tool Capability Registry Manifest & Capability-Driven Selection
    # -------------------------------------------------------------------------
    def test_tool_capability_registry_manifest_and_goal_selection(self) -> None:
        manifest = export_manifest()
        self.assertEqual(manifest['schema'], REGISTRY_SCHEMA)
        self.assertEqual(manifest['tool_count'], 12)
        self.assertEqual(len(manifest['tools']), 12)

        expected_names = {
            'deterministic_audit',
            'computed_facts',
            'qualifier_disambiguation',
            'citation_metadata_audit',
            'submission_readiness',
            'consistency_impact',
            'evidence_intelligence',
            'evidence_invalidation',
            'venue_gap_analysis',
            'rebuttal_preview',
            'react_deep_investigation',
            'human_confirmation_gate',
        }
        actual_names = {t['name'] for t in manifest['tools']}
        self.assertEqual(actual_names, expected_names)

        required_fields = (
            'name',
            'title',
            'description',
            'track',
            'input_schema',
            'output_schema',
            'preconditions',
            'side_effects',
            'timeout_s',
            'idempotent',
            'parallel_safe',
            'retry_policy',
            'permission_level',
            'task_types',
            'openjiuwen_compatible',
            'mcp_mapped',
        )
        for tool in manifest['tools']:
            for field in required_fields:
                self.assertIn(field, tool, f'{tool["name"]} 缺少字段 {field}')
            self.assertIn('max_retries', tool['retry_policy'])
            self.assertIn('backoff_ms', tool['retry_policy'])
            self.assertIn('retryable_errors', tool['retry_policy'])

        # Capability-driven goal differentiation
        sel_venue = select_tools_for_goal('对照 ACL 与 NeurIPS 检查目标刊物规范差距并追踪证据失效', {'document': self.qasper_doc})
        venue_tools = [s['tool_name'] for s in sel_venue]
        self.assertIn('deterministic_audit', venue_tools)
        self.assertIn('venue_gap_analysis', venue_tools)
        self.assertIn('evidence_invalidation', venue_tools)

        sel_stats = select_tools_for_goal('统计复算与参考文献引文核查', {'document': self.qasper_doc})
        by_name = {s['tool_name']: s for s in sel_stats}
        self.assertIn('computed_facts', by_name)
        self.assertIn('citation_metadata_audit', by_name)
        # QASPER mutated has 0 test_rows & 0 structured references -> preconditions accurately flagged!
        self.assertFalse(by_name['computed_facts']['preconditions_met'])
        self.assertIn('has_experiment', by_name['computed_facts']['missing_preconditions'])
        self.assertFalse(by_name['citation_metadata_audit']['preconditions_met'])
        self.assertIn('has_citations', by_name['citation_metadata_audit']['missing_preconditions'])

        sel_hitl = select_tools_for_goal('需要作者人工审批确认与深度调查', {'document': self.sample_doc})
        hitl_tools = [s['tool_name'] for s in sel_hitl]
        self.assertIn('react_deep_investigation', hitl_tools)
        self.assertIn('human_confirmation_gate', hitl_tools)

    # -------------------------------------------------------------------------
    # 2. Kahn's Algorithm DAG Cycle & Missing Dependency Validation
    # -------------------------------------------------------------------------
    def test_dag_cycle_detection_and_valid_dag(self) -> None:
        valid_steps = [
            {'step_id': 's1', 'tool_name': 'deterministic_audit', 'depends_on': []},
            {'step_id': 's2', 'tool_name': 'submission_readiness', 'depends_on': ['s1']},
            {'step_id': 's3', 'tool_name': 'consistency_impact', 'depends_on': ['s1']},
            {'step_id': 's4', 'tool_name': 'evidence_intelligence', 'depends_on': ['s2', 's3']},
        ]
        ok = validate_dag(valid_steps)
        self.assertTrue(ok['valid'])
        self.assertFalse(ok['has_cycle'])
        self.assertEqual(ok['cycle_nodes'], [])
        self.assertEqual(ok['topological_order'][0], 's1')
        self.assertEqual(ok['topological_order'][-1], 's4')
        self.assertEqual(ok['parallel_layers'], [['s1'], ['s2', 's3'], ['s4']])

        # Direct 3-node cycle: s2 -> s3 -> s4 -> s2
        cyclic_steps = [
            {'step_id': 's1', 'tool_name': 'deterministic_audit', 'depends_on': []},
            {'step_id': 's2', 'tool_name': 'submission_readiness', 'depends_on': ['s1', 's4']},
            {'step_id': 's3', 'tool_name': 'consistency_impact', 'depends_on': ['s2']},
            {'step_id': 's4', 'tool_name': 'evidence_intelligence', 'depends_on': ['s3']},
        ]
        bad_cycle = validate_dag(cyclic_steps)
        self.assertFalse(bad_cycle['valid'])
        self.assertTrue(bad_cycle['has_cycle'])
        self.assertEqual(set(bad_cycle['cycle_nodes']), {'s2', 's3', 's4'})

        # Self-loop
        self_loop = [
            {'step_id': 's1', 'tool_name': 'deterministic_audit', 'depends_on': ['s1']},
        ]
        bad_self = validate_dag(self_loop)
        self.assertFalse(bad_self['valid'])
        self.assertTrue(bad_self['has_cycle'])
        self.assertEqual(bad_self['cycle_nodes'], ['s1'])

        # Missing dependency + duplicate ID
        broken_deps = [
            {'step_id': 's1', 'tool_name': 'deterministic_audit', 'depends_on': ['ghost_node']},
            {'step_id': 's1', 'tool_name': 'submission_readiness', 'depends_on': []},
        ]
        bad_missing = validate_dag(broken_deps)
        self.assertFalse(bad_missing['valid'])
        self.assertEqual(len(bad_missing['missing_dependencies']), 1)
        self.assertEqual(bad_missing['missing_dependencies'][0]['missing_dependency'], 'ghost_node')
        self.assertEqual(bad_missing['duplicate_step_ids'], ['s1'])

    # -------------------------------------------------------------------------
    # 3. Idempotency Key Deduplication
    # -------------------------------------------------------------------------
    def test_idempotency_key_prevents_duplicate_runs(self) -> None:
        first = create_and_run_v6_task(
            self.clean_doc,
            '投稿前全面自查',
            project_id='prj_idem',
            idempotency_key='submit-key-001',
            db_path=self.db_path,
        )
        self.assertEqual(first['schema'], ORCHESTRATOR_SCHEMA)
        self.assertFalse(first['idempotent_replay'])
        self.assertEqual(first['status'], 'completed')

        # Identical idempotency_key returns existing run without duplicate DB row
        second = create_and_run_v6_task(
            self.clean_doc,
            '投稿前全面自查',
            project_id='prj_idem',
            idempotency_key='submit-key-001',
            force_new=False,
            db_path=self.db_path,
        )
        self.assertTrue(second['idempotent_replay'])
        self.assertEqual(second['run_id'], first['run_id'])
        self.assertEqual(len(list_v6_tasks(project_id='prj_idem', db_path=self.db_path)), 1)

        # force_new=True bypasses idempotency replay and creates a new run
        third = create_and_run_v6_task(
            self.clean_doc,
            '投稿前全面自查',
            project_id='prj_idem',
            idempotency_key='submit-key-001',
            force_new=True,
            db_path=self.db_path,
        )
        self.assertFalse(third['idempotent_replay'])
        self.assertNotEqual(third['run_id'], first['run_id'])
        self.assertEqual(len(list_v6_tasks(project_id='prj_idem', db_path=self.db_path)), 2)

    # -------------------------------------------------------------------------
    # 4 & 5. Dynamic Mid-Run Replanning + HITL Checkpoint Pause & Approve Resume
    # -------------------------------------------------------------------------
    def test_dynamic_replanning_and_hitl_checkpoint_on_qasper_mutated(self) -> None:
        run = create_and_run_v6_task(
            self.qasper_doc,
            '全面检查论文结果、方法、图表和结论一致性并触发动态重规划与人工确认',
            project_id='prj_qasper',
            allow_model=False,
            db_path=self.db_path,
        )

        # Verify SQLite WAL mode on disk
        with closing(sqlite3.connect(self.db_path)) as conn:
            mode = conn.execute('PRAGMA journal_mode').fetchone()[0]
        self.assertEqual(str(mode).lower(), 'wal')

        # Epistemic telemetry assertions
        self.assertIn('预估值', run['budget']['estimated_range_label'])
        self.assertEqual(run['usage']['model_calls'], 0)
        self.assertIsNone(run['usage']['tokens_reported'])

        # Dynamic mid-run replanning MUST have triggered after deterministic_audit found confirmed conflict!
        self.assertGreaterEqual(len(run['replan_history']), 1)
        first_replan = run['replan_history'][0]
        self.assertEqual(first_replan['trigger_tool'], 'deterministic_audit')
        self.assertIn('evidence_intelligence', first_replan['added_tools'])
        self.assertGreaterEqual(first_replan['confirmed_findings_count'], 1)

        # Verify run paused cleanly at awaiting_human checkpoint
        self.assertEqual(run['status'], 'awaiting_human')
        self.assertEqual(run['pause_reason'], 'human_checkpoint')
        cp = run['pending_checkpoint']
        self.assertIsNotNone(cp)
        self.assertEqual(cp['status'], 'pending')
        self.assertEqual(cp['action_type'], 'confirm_evidence_sufficiency')
        self.assertEqual(cp['allowed_decisions'], ['approve', 'reject', 'request_revision'])

        # Steps before gate completed cleanly (including dynamically spliced evidence_intelligence)
        steps_by_tool = {s['tool_name']: s for s in run['steps']}
        self.assertEqual(steps_by_tool['deterministic_audit']['status'], 'completed')
        self.assertEqual(steps_by_tool['evidence_intelligence']['status'], 'completed')
        self.assertTrue(steps_by_tool['evidence_intelligence']['dynamically_added'])
        self.assertEqual(steps_by_tool['human_confirmation_gate']['status'], 'awaiting_human')

        # Strict HITL guard: cannot resume awaiting_human without explicit author decision
        with self.assertRaises(ValueError):
            resume_v6_task(run['run_id'], self.qasper_doc, db_path=self.db_path)

        # Approve checkpoint and prove 0 recomputation of already-completed deterministic_audit!
        with mock.patch(
            'prototype.engine.review',
            side_effect=AssertionError('已完成步骤 deterministic_audit 不得在人工审批恢复时重复计算'),
        ):
            completed = resume_v6_task(
                run['run_id'],
                self.qasper_doc,
                decision='approve',
                checkpoint_id=cp['checkpoint_id'],
                author_note='已核对 QASPER 探针表格冲突并确认保留工单待修订',
                db_path=self.db_path,
            )

        self.assertEqual(completed['status'], 'completed')
        self.assertIsNone(completed['pending_checkpoint'])
        self.assertGreaterEqual(completed['usage']['skipped_already_completed_count'], 2)
        done_by_tool = {s['tool_name']: s for s in completed['steps']}
        self.assertEqual(done_by_tool['deterministic_audit']['execution_count'], 1)
        self.assertEqual(done_by_tool['evidence_intelligence']['execution_count'], 1)
        self.assertEqual(done_by_tool['human_confirmation_gate']['status'], 'completed')
        self.assertEqual(completed['checkpoints'][0]['status'], 'approved')
        self.assertIn('已核对 QASPER', completed['checkpoints'][0]['author_note'])

    def test_precondition_skip_and_checkpoint_reject_and_manual_replan(self) -> None:
        # Goal explicitly demands computed_facts & citation_metadata_audit on QASPER (0 test_rows, 0 references)
        run = create_and_run_v6_task(
            self.qasper_doc,
            '统计复算、限定词消歧与引文元数据核查',
            project_id='prj_precond',
            db_path=self.db_path,
        )
        by_tool = {s['tool_name']: s for s in run['steps']}
        self.assertEqual(by_tool['computed_facts']['status'], 'skipped_precondition')
        self.assertIn('前置条件未满足', by_tool['computed_facts']['skip_reason'])
        self.assertEqual(by_tool['citation_metadata_audit']['status'], 'skipped_precondition')
        self.assertEqual(by_tool['qualifier_disambiguation']['status'], 'completed')
        # Dynamic replan also spliced evidence_intelligence + human_confirmation_gate -> awaiting_human
        self.assertEqual(run['status'], 'awaiting_human')

        # Reject checkpoint cleanly via resolve_checkpoint
        cp_id = run['pending_checkpoint']['checkpoint_id']
        rejected = resolve_checkpoint(
            run['run_id'],
            cp_id,
            'reject',
            '暂缓通过，先补充目标刊物差距与失效指纹',
            document=self.qasper_doc,
            db_path=self.db_path,
        )
        self.assertEqual(rejected['status'], 'paused')
        self.assertEqual(rejected['pause_reason'], 'checkpoint_rejected')
        self.assertEqual(rejected['checkpoints'][0]['status'], 'rejected')

        # Manual replan appends venue_gap_analysis + evidence_invalidation without recomputing done steps!
        with mock.patch(
            'prototype.engine.review',
            side_effect=AssertionError('手动重规划不得重算已完成步骤 deterministic_audit'),
        ):
            replanned = replan_v6_task(
                run['run_id'],
                self.qasper_doc,
                new_goal='补充 ACL 目标刊物规范差距与证据失效指纹',
                extra_tools=['venue_gap_analysis', 'evidence_invalidation'],
                db_path=self.db_path,
            )

        self.assertGreaterEqual(replanned['usage']['skipped_already_completed_count'], 2)
        rp_by_tool = {s['tool_name']: s for s in replanned['steps']}
        self.assertEqual(rp_by_tool['venue_gap_analysis']['status'], 'completed')
        self.assertEqual(rp_by_tool['evidence_invalidation']['status'], 'completed')
        self.assertEqual(rp_by_tool['deterministic_audit']['execution_count'], 1)

    # -------------------------------------------------------------------------
    # 6. Budget Cap Enforcement (`max_tool_calls=1`)
    # -------------------------------------------------------------------------
    def test_budget_cap_enforcement_pauses_cleanly(self) -> None:
        paused = create_and_run_v6_task(
            self.qasper_doc,
            '全面检查论文一致性与投稿体检',
            project_id='prj_budget',
            budget={'max_tool_calls': 1, 'max_wall_s': 30.0},
            db_path=self.db_path,
        )
        self.assertEqual(paused['status'], 'paused')
        self.assertEqual(paused['pause_reason'], 'budget_limit_reached')
        self.assertEqual(paused['usage']['tool_calls'], 1)
        self.assertTrue(
            any(ev.get('event') == 'budget_limit_reached' and ev.get('limit_name') == 'max_tool_calls' for ev in paused['trace'])
        )

        # Raising budget on resume continues cleanly with 0 recomputation of step_1
        with mock.patch(
            'prototype.engine.review',
            side_effect=AssertionError('预算扩容恢复时不得重算 step_1'),
        ):
            resumed = resume_v6_task(
                paused['run_id'],
                self.qasper_doc,
                budget={'max_tool_calls': 12},
                db_path=self.db_path,
            )
        self.assertIn(resumed['status'], ('awaiting_human', 'completed'))
        self.assertGreaterEqual(resumed['usage']['skipped_already_completed_count'], 1)

    # -------------------------------------------------------------------------
    # 7. Controlled Fault Injection -> Retry Cap -> Failed -> Recovery Resume
    # -------------------------------------------------------------------------
    def test_controlled_fault_injection_retry_cap_and_recovery_resume(self) -> None:
        failed = create_and_run_v6_task(
            self.clean_doc,
            '投稿前 12 维体检与一致性检查',
            project_id='prj_fault',
            budget={'max_tool_calls': 12, 'max_retries': 2},
            inject_failure_step='submission_readiness',
            db_path=self.db_path,
        )
        self.assertEqual(failed['status'], 'failed')
        self.assertIn('Controlled fault injected', str(failed['error']))
        self.assertEqual(failed['usage']['retries'], 2)

        by_tool = {s['tool_name']: s for s in failed['steps']}
        self.assertEqual(by_tool['deterministic_audit']['status'], 'completed')
        self.assertEqual(by_tool['deterministic_audit']['execution_count'], 1)
        self.assertEqual(by_tool['submission_readiness']['status'], 'failed')
        self.assertEqual(by_tool['submission_readiness']['attempts'], 3)  # 1 initial + 2 retries

        # Resume WITHOUT fault injection -> step_1 is NOT recomputed and run reaches completed!
        with mock.patch(
            'prototype.engine.review',
            side_effect=AssertionError('故障恢复时已完成步骤 deterministic_audit 不得重算'),
        ):
            recovered = resume_v6_task(
                failed['run_id'],
                self.clean_doc,
                db_path=self.db_path,
            )

        self.assertEqual(recovered['status'], 'completed')
        self.assertIsNone(recovered['error'])
        self.assertGreaterEqual(recovered['usage']['skipped_already_completed_count'], 1)
        rec_by_tool = {s['tool_name']: s for s in recovered['steps']}
        self.assertEqual(rec_by_tool['deterministic_audit']['execution_count'], 1)
        self.assertEqual(rec_by_tool['submission_readiness']['status'], 'completed')

    # -------------------------------------------------------------------------
    # 8. Cancellation Semantics & Project Isolation on Listing
    # -------------------------------------------------------------------------
    def test_cancellation_and_project_id_isolation(self) -> None:
        run_a = create_and_run_v6_task(
            self.qasper_doc,
            '全面一致性核查',
            project_id='prj_alpha',
            db_path=self.db_path,
        )
        run_b = create_and_run_v6_task(
            self.clean_doc,
            '投稿前体检',
            project_id='prj_beta',
            db_path=self.db_path,
        )

        # Project isolation check
        alpha_runs = list_v6_tasks(project_id='prj_alpha', db_path=self.db_path)
        beta_runs = list_v6_tasks(project_id='prj_beta', db_path=self.db_path)
        all_runs = list_v6_tasks(db_path=self.db_path)
        self.assertEqual([r['run_id'] for r in alpha_runs], [run_a['run_id']])
        self.assertEqual([r['run_id'] for r in beta_runs], [run_b['run_id']])
        self.assertEqual(len(all_runs), 2)

        # Status filter check
        waiting = list_v6_tasks(status='awaiting_human', db_path=self.db_path)
        self.assertEqual([r['run_id'] for r in waiting], [run_a['run_id']])

        # Cancel awaiting_human run cleanly
        cancelled = cancel_v6_task(run_a['run_id'], reason='作者改用修订稿重跑', db_path=self.db_path)
        self.assertEqual(cancelled['status'], 'cancelled')
        self.assertIsNone(cancelled['pending_checkpoint'])
        self.assertEqual(cancelled['checkpoints'][0]['status'], 'cancelled')
        # Completed step evidence preserved
        self.assertEqual(cancelled['steps'][0]['status'], 'completed')

        # Reload from SQLite WAL confirms persistence
        fetched = get_v6_task(run_a['run_id'], db_path=self.db_path)
        self.assertIsNotNone(fetched)
        self.assertEqual(fetched['status'], 'cancelled')

        # Completed run is an immutable archive and cannot be cancelled
        with self.assertRaises(ValueError):
            cancel_v6_task(run_b['run_id'], db_path=self.db_path)

    # -------------------------------------------------------------------------
    # 8b. Request Revision Checkpoint, Delta Invalidation & Venue Gap Analysis
    # -------------------------------------------------------------------------
    def test_request_revision_delta_invalidation_and_venue_gap_analysis(self) -> None:
        run = create_and_run_v6_task(
            self.qasper_doc,
            '对照 ACL 与 NeurIPS 检查目标刊物规范差距并追踪证据失效',
            project_id='prj_venue',
            db_path=self.db_path,
        )
        self.assertEqual(run['status'], 'awaiting_human')
        by_tool = {s['tool_name']: s for s in run['steps']}
        self.assertEqual(by_tool['venue_gap_analysis']['status'], 'completed')
        self.assertEqual(by_tool['venue_gap_analysis']['details']['venue_id'], 'acl_emnlp')
        self.assertIn('不预测录用', by_tool['venue_gap_analysis']['details']['epistemic_notice'])
        self.assertEqual(by_tool['evidence_invalidation']['status'], 'completed')
        self.assertEqual(by_tool['evidence_invalidation']['details']['mode'], 'baseline_established')

        # Author chooses request_revision at HITL checkpoint
        cp_id = run['pending_checkpoint']['checkpoint_id']
        rev_req = resolve_checkpoint(
            run['run_id'],
            cp_id,
            'request_revision',
            '将先修正探针冲突段落后再复检',
            db_path=self.db_path,
        )
        self.assertEqual(rev_req['status'], 'paused')
        self.assertEqual(rev_req['pause_reason'], 'author_requested_revision')
        self.assertEqual(rev_req['checkpoints'][0]['status'], 'revision_requested')

        # Delta invalidation detection when a baseline_document differs from revised document
        revised_doc = copy.deepcopy(self.clean_doc)
        revised_doc['manuscript']['paragraphs'][1]['text'] = (
            'We evaluate a binary classifier on 4 held-out samples from Site-A and achieve 80.0% accuracy (edited).'
        )
        delta_run = create_and_run_v6_task(
            revised_doc,
            '检查修订后的证据失效依赖指纹',
            project_id='prj_venue',
            baseline_document=self.clean_doc,
            db_path=self.db_path,
        )
        delta_by_tool = {s['tool_name']: s for s in delta_run['steps']}
        self.assertEqual(delta_by_tool['evidence_invalidation']['status'], 'completed')
        self.assertEqual(delta_by_tool['evidence_invalidation']['details']['mode'], 'delta_invalidation_check')

    def test_budget_retry_cap_respects_lower_budget_bound(self) -> None:
        # submission_readiness allows max_retries=2, but budget caps max_retries=1
        failed = create_and_run_v6_task(
            self.clean_doc,
            '投稿前 12 维体检',
            project_id='prj_retry_cap',
            budget={'max_tool_calls': 12, 'max_retries': 1},
            inject_failure_step='submission_readiness',
            db_path=self.db_path,
        )
        self.assertEqual(failed['status'], 'failed')
        self.assertEqual(failed['usage']['retries'], 1)
        by_tool = {s['tool_name']: s for s in failed['steps']}
        self.assertEqual(by_tool['submission_readiness']['attempts'], 2)  # 1 initial + 1 retry

    # -------------------------------------------------------------------------
    # 9. Frontend JS Syntax (`node --check`) & Design System Compliance
    # -------------------------------------------------------------------------
    def test_v6_agent_control_js_syntax_and_design_invariants(self) -> None:
        self.assertTrue(V6_JS_PATH.is_file(), f'缺少前端文件：{V6_JS_PATH}')
        js = V6_JS_PATH.read_text(encoding='utf-8')

        for token in (
            'v6-agent-control-panel',
            'window.lunhengV6AgentControl',
            'refresh',
            'startGoal',
            '/api/v6/tools',
            '/api/v6/agent/runs',
            '/api/v6/agent/runs/resume',
            '/api/v6/agent/runs/replan',
            '/api/v6/agent/runs/cancel',
            '全面检查论文结果、方法、图表和结论一致性并触发动态重规划与人工确认',
            '等待人工确认',
            '批准继续',
            '退回重规划',
            '预估值',
        ):
            self.assertIn(token, js, f'v6_agent_control.js 缺少必需契约标记：{token}')

        # Extract injected CSS template literal and verify strict V5/V6 design invariants
        css_match = re.search(r'style\.textContent\s*=\s*`([\s\S]*?)`;', js)
        self.assertIsNotNone(css_match, '未能提取 v6_agent_control.js 注入样式表')
        css = re.sub(r'/\*.*?\*/', '', css_match.group(1), flags=re.S)

        self.assertNotRegex(css, r'border-(?:left|inline-start)(?:-color|-style|-width)?\s*:')
        self.assertNotRegex(css, r'(?:font|font-weight)\s*:\s*(?:[^;{}]*?\s)?(?:650|700|800|900|bold|bolder)\b')
        self.assertNotRegex(css, r'letter-spacing\s*:\s*-')
        self.assertEqual(re.findall(r'#[0-9a-fA-F]{3,8}\b', css), [], '样式中不得硬编码十六进制颜色')

        node = shutil.which('node')
        self.assertIsNotNone(node, '需要 node 执行语法检查')
        proc = subprocess.run(
            [node, '--check', str(V6_JS_PATH)],
            capture_output=True,
            text=True,
            timeout=15,
        )
        self.assertEqual(proc.returncode, 0, f'node --check 失败：\n{proc.stderr}')


if __name__ == '__main__':
    unittest.main()
