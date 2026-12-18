# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Comprehensive tests for V8 Round 4 Direction F:
Long-Running Research Task Center (`long_task_center_v4.py`),
Proactive State-Driven Follow-ups, and Governed Experience Sedimentation & Rollback.

Verifies 100% real engine execution (0 mocks, 0 LLM calls, 0 external network calls):
  1. Exact 9-state strict lifecycle & legal/illegal transitions
  2. Real engine DAG execution with rich task record schema & epistemic honesty flags
  3. SQLite WAL step checkpointing, pause, simulated crash -> recoverable -> resume
     (including across fresh store instances) with `duplicate_executions == 0`
  4. Hard authority gate: model/agent/system approval raises `TaskAuthorityError`
     (subclass of `PermissionError`, HTTP 403 equivalent); only `author` + `human_approved=True` completes
  5. Strict cross-project isolation across tasks, follow-ups, experience memory & rollbacks
  6. Append-only SHA-256 hash-chained `task_audit_log_v4` + SQLite trigger tamper protection
  7. 100% real SQLite state-driven proactive follow-ups across all 5 categories
  8. Governed experience sedimentation view & author-only rollback with privacy/production invariants
"""
from __future__ import annotations

from pathlib import Path
import sqlite3
import tempfile
import unittest

from prototype.long_task_center_v4 import (
    ALLOWED_TASK_TRANSITIONS_V4,
    SCHEMA_GOVERNED_EXPERIENCE_V4,
    SCHEMA_LONG_TASK_CENTER_V4,
    SCHEMA_PROACTIVE_FOLLOWUPS_V4,
    STEP_1_QUALITY_V2,
    STEP_2_EXPERT_COLLAB_V2,
    STEP_3_TICKET_SYNC_V2,
    STEP_4_READINESS_TRACE_V3,
    STEP_5_HUMAN_GATE,
    TASK_STATE_LABELS_ZH,
    TASK_STATES_V4,
    HumanConfirmationRequiredError,
    InvalidTaskTransitionError,
    LongTaskCenterStoreV4,
    TaskAuthorityError,
    advance_or_execute_task,
    cancel_task,
    compute_proactive_followups_v4,
    create_and_plan_task,
    get_governed_experience_overview_v4,
    get_task_v4,
    list_tasks_v4,
    pause_task,
    record_task_revision_impact_v4,
    register_project_candidate_rule_v4,
    resume_task,
    rollback_experience_or_rule_v4,
    verify_task_audit_chain,
)
from prototype.quality_rules import QualityRuleStore
from prototype.research_innovations_v2 import ResearchDecisionMemoryStore
from prototype.ticket_workflow_v2 import TicketWorkflowStoreV2


def _sample_clinical_manuscript_v1() -> dict:
    return {
        'manuscript': {
            'title': 'Retrospective Cohort Evaluation of Biomarker Z in Emergency Sepsis Care',
            'paragraphs': [
                {
                    'id': 'p1',
                    'section': 'Abstract',
                    'text': (
                        'Background: Biomarker Z was evaluated in 96 retrospective patients. '
                        'Results: Biomarker Z achieved accuracy 0.94 (p = 0.014) and proves causal reduction in mortality.'
                    ),
                },
                {
                    'id': 'p2',
                    'section': 'Methods',
                    'text': (
                        'We performed a single-center retrospective observational cohort study of n = 96 patients '
                        'using random train/test split and logistic regression without reporting missing data handling.'
                    ),
                },
                {
                    'id': 'p3',
                    'section': 'Results',
                    'text': (
                        'In Figure 1, Biomarker Z achieved accuracy 0.94 (p = 0.014) compared with baseline [1].'
                    ),
                },
                {
                    'id': 'p4',
                    'section': 'Discussion',
                    'text': (
                        'Our observational cohort proves that Biomarker Z causally improves survival across all hospitals.'
                    ),
                },
            ],
        },
        'references': [
            {'id': 'ref1', 'title': 'Baseline Sepsis Score Evaluation', 'year': 2022},
        ],
    }


def _sample_clinical_manuscript_v2_revised() -> dict:
    doc = _sample_clinical_manuscript_v1()
    doc['manuscript']['paragraphs'][3]['text'] = (
        'Our observational cohort suggests an association between Biomarker Z and lower observed mortality '
        'in this single-center cohort; prospective multicenter validation is required before causal inference.'
    )
    return doc


def _sample_candidate_rule(rule_id: str = 'CS_CUSTOM_LEAK_GUARD_V4') -> dict:
    return {
        'rule_id': rule_id,
        'discipline': 'engineering_cs',
        'version': '1.0.0',
        'status': 'active',   # Deliberately try to force active -> MUST be blocked to candidate!
        'enabled': True,      # Deliberately try to force enabled -> MUST be overridden to False!
        'title_zh': '测试集预处理泄漏防线（候选规则）',
        'title_en': 'Test-Set Preprocessing Leakage Guard (Candidate)',
        'applicable_study_types': ['ml_benchmark', 'unknown'],
        'trigger_condition': {'any_patterns': [r'train/test split|cross-validation|benchmark']},
        'required_evidence': ['Explicit statement that normalization/feature scaling is fitted on training split only'],
        'evaluation_logic': {
            'mode': 'presence_audit',
            'satisfy_patterns': [r'fitted only on (the )?training', r'fit on train'],
            'partial_patterns': [r'train/test split'],
        },
        'risk_level': 'high',
        'evidence_sufficiency_requirement': 'Verbatim statement in Methods detailing leakage prevention.',
        'exceptions': [],
        'source_basis': 'ML Reproducibility Checklist v2.0',
        'test_cases': [
            {
                'name': 'satisfies_leakage_guard',
                'study_type': 'ml_benchmark',
                'text': 'We used a train/test split and normalization was fitted only on the training set.',
                'expected_status': 'satisfied',
            },
            {
                'name': 'partial_missing_fit_scope',
                'study_type': 'ml_benchmark',
                'text': 'We used a train/test split and evaluated accuracy.',
                'expected_status': 'partial',
            },
        ],
        'updated_at': '2026-12-17T00:00:00Z',
        'requires_human_confirmation': True,
    }


class TestLongTaskCenterV4(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix='lunheng_v8r4_ltc_')
        self.storage_dir = Path(self._tmp.name)
        self.store = LongTaskCenterStoreV4(storage_dir=self.storage_dir)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    # ------------------------------------------------------------------
    # 1. Strict 9-State Lifecycle & Transition Matrix
    # ------------------------------------------------------------------

    def test_exact_9_states_and_chinese_labels(self) -> None:
        expected = (
            'pending',
            'planning',
            'running',
            'awaiting_human',
            'paused',
            'recoverable',
            'completed',
            'failed',
            'cancelled',
        )
        self.assertEqual(TASK_STATES_V4, expected)
        self.assertEqual(len(TASK_STATES_V4), 9)
        for st in TASK_STATES_V4:
            self.assertIn(st, TASK_STATE_LABELS_ZH)
            self.assertTrue(bool(TASK_STATE_LABELS_ZH[st].strip()))
            self.assertIn(st, ALLOWED_TASK_TRANSITIONS_V4)
            for nxt in ALLOWED_TASK_TRANSITIONS_V4[st]:
                self.assertIn(nxt, TASK_STATES_V4)
        self.assertEqual(ALLOWED_TASK_TRANSITIONS_V4['completed'], ())
        self.assertEqual(ALLOWED_TASK_TRANSITIONS_V4['cancelled'], ())

    # ------------------------------------------------------------------
    # 2. Full WAL Lifecycle: pending -> planning -> paused -> running ->
    #    paused -> recoverable -> resume (0 duplicates) -> awaiting_human -> completed
    # ------------------------------------------------------------------

    def test_full_wal_interrupt_recoverable_resume_zero_duplicates_and_schema(self) -> None:
        pid = 'proj_wal_001'
        doc = _sample_clinical_manuscript_v1()

        # Create & plan (pending -> planning -> paused)
        created = create_and_plan_task(
            pid,
            '对临床回顾性队列稿件执行质量审查、专家协同与工单闭环',
            doc,
            discipline='clinical',
            storage_dir=self.storage_dir,
        )
        self.assertEqual(created['schema'], SCHEMA_LONG_TASK_CENTER_V4)
        self.assertEqual(created['status'], 'paused')
        self.assertEqual(created['status_label_zh'], '暂停')
        self.assertEqual(created['project_id'], pid)
        self.assertTrue(created['dag_validation']['cycle_free'])
        self.assertEqual(len(created['plan_steps']), 5)
        self.assertTrue(created['requires_human_confirmation'])
        self.assertFalse(created['risks_and_uncertainty']['raw_data_verified'])
        self.assertFalse(created['risks_and_uncertainty']['predicts_acceptance'])
        self.assertIsNone(created['risks_and_uncertainty']['acceptance_probability'])
        self.assertEqual(created['recovery_state']['wal_journal_mode'], 'wal')

        # Verify audit log recorded pending -> planning -> paused
        audit_states = [(e['from_status'], e['to_status']) for e in created['task_audit_log']]
        self.assertEqual(audit_states[:3], [('', 'pending'), ('pending', 'planning'), ('planning', 'paused')])

        tid = created['task_id']

        # Execute Step 1 and pause cleanly (`paused`)
        paused_s1 = advance_or_execute_task(
            tid,
            pid,
            pause_after_step=STEP_1_QUALITY_V2,
            storage_dir=self.storage_dir,
        )
        self.assertEqual(paused_s1['status'], 'paused')
        self.assertEqual(paused_s1['completed_steps'], [STEP_1_QUALITY_V2])
        self.assertEqual(paused_s1['current_step'], STEP_2_EXPERT_COLLAB_V2)
        self.assertEqual(paused_s1['recovery_state']['duplicate_executions'], 0)
        self.assertGreaterEqual(paused_s1['recovery_state']['checkpoint_seq'], 1)
        self.assertTrue(paused_s1['last_executed_at'])

        # Resume -> Execute Step 2 and simulate crash/interruption right after WAL commit (`recoverable`)
        rec_s2 = resume_task(
            tid,
            pid,
            actor='author',
            human_approved=False,
            simulate_interrupt_after_step=STEP_2_EXPERT_COLLAB_V2,
            storage_dir=self.storage_dir,
        )
        self.assertEqual(rec_s2['status'], 'recoverable')
        self.assertEqual(rec_s2['status_label_zh'], '可恢复')
        self.assertEqual(rec_s2['completed_steps'], [STEP_1_QUALITY_V2, STEP_2_EXPERT_COLLAB_V2])
        self.assertEqual(rec_s2['recovery_state']['duplicate_executions'], 0)
        self.assertIn(STEP_1_QUALITY_V2, rec_s2['recovery_state']['reused_steps'])
        self.assertTrue(rec_s2['recovery_state']['resumable'])
        # Real expert collaboration executed with explicit selected & not_executed
        self.assertIn('selected', rec_s2['experts_involved'])
        self.assertIn('not_executed', rec_s2['experts_involved'])
        self.assertGreaterEqual(len(rec_s2['experts_involved']['selected']), 1)
        self.assertIsNotNone(rec_s2['experts_involved']['expert_run_id'])

        # Simulate process restart: instantiate brand-new store pointing at the same SQLite WAL DB!
        restarted_store = LongTaskCenterStoreV4(storage_dir=self.storage_dir)
        awaiting = restarted_store.resume_task(tid, pid, actor='author', human_approved=False)
        self.assertEqual(awaiting['status'], 'awaiting_human')
        self.assertEqual(awaiting['status_label_zh'], '等待人工确认')
        self.assertEqual(
            awaiting['completed_steps'],
            [STEP_1_QUALITY_V2, STEP_2_EXPERT_COLLAB_V2, STEP_3_TICKET_SYNC_V2, STEP_4_READINESS_TRACE_V3],
        )
        self.assertEqual(awaiting['pending_steps'], [STEP_5_HUMAN_GATE])
        self.assertEqual(awaiting['current_step'], STEP_5_HUMAN_GATE)
        self.assertEqual(awaiting['recovery_state']['duplicate_executions'], 0)
        self.assertIn(STEP_1_QUALITY_V2, awaiting['recovery_state']['reused_steps'])
        self.assertIn(STEP_2_EXPERT_COLLAB_V2, awaiting['recovery_state']['reused_steps'])
        self.assertGreater(len(awaiting['evidence_sources']), 1)
        self.assertFalse(awaiting['risks_and_uncertainty']['raw_data_verified'])
        self.assertFalse(awaiting['risks_and_uncertainty']['predicts_acceptance'])

        # Verify calling advance_or_execute_task again cannot bypass human gate
        still_waiting = advance_or_execute_task(tid, pid, storage_dir=self.storage_dir)
        self.assertEqual(still_waiting['status'], 'awaiting_human')

        # Author without human_approved=True is blocked with HumanConfirmationRequiredError
        with self.assertRaises(HumanConfirmationRequiredError):
            resume_task(tid, pid, actor='author', human_approved=False, storage_dir=self.storage_dir)

        # Author WITH human_approved=True completes task with 0 duplicate executions!
        completed = resume_task(
            tid,
            pid,
            actor='author',
            human_approved=True,
            confirmation_note='作者已逐条核验质量发现、专家分歧与工单列表，确认闭环。',
            storage_dir=self.storage_dir,
        )
        self.assertEqual(completed['status'], 'completed')
        self.assertEqual(completed['status_label_zh'], '已完成')
        self.assertEqual(len(completed['completed_steps']), 5)
        self.assertEqual(completed['pending_steps'], [])
        self.assertEqual(completed['current_step'], '')
        self.assertEqual(completed['recovery_state']['duplicate_executions'], 0)
        self.assertTrue(completed['human_confirmation']['confirmed'])
        self.assertEqual(completed['human_confirmation']['confirmed_by'], 'author')
        for step in completed['plan_steps']:
            self.assertEqual(step['status'], 'completed')
            self.assertEqual(step['execution_count'], 1)

        # Terminal state cannot be resumed or cancelled
        with self.assertRaises(InvalidTaskTransitionError):
            resume_task(tid, pid, actor='author', human_approved=True, storage_dir=self.storage_dir)
        with self.assertRaises(InvalidTaskTransitionError):
            cancel_task(tid, pid, actor='author', reason='too late', storage_dir=self.storage_dir)

        # Verify full SHA-256 hash chain matches head
        chain = verify_task_audit_chain(pid, storage_dir=self.storage_dir)
        self.assertTrue(chain['valid'])
        self.assertEqual(chain['broken_entries'], [])
        self.assertEqual(chain['head_hash'], completed['audit_chain_head'])
        self.assertEqual(chain['checked'], len(completed['task_audit_log']))

    # ------------------------------------------------------------------
    # 3. Hard Authority Gate (Model / Agent / System -> PermissionError / HTTP 403)
    # ------------------------------------------------------------------

    def test_model_cannot_approve_or_complete_human_gated_task(self) -> None:
        pid = 'proj_auth_gate'
        task = create_and_plan_task(
            pid,
            '验证模型永不可自动确认长任务门禁',
            _sample_clinical_manuscript_v1(),
            discipline='clinical',
            storage_dir=self.storage_dir,
        )
        tid = task['task_id']
        waiting = advance_or_execute_task(tid, pid, storage_dir=self.storage_dir)
        self.assertEqual(waiting['status'], 'awaiting_human')

        # Model, agent, system attempts MUST raise PermissionError (TaskAuthorityError, http_status=403)
        for bad_actor in ('model', 'agent', 'system'):
            with self.assertRaises(PermissionError) as ctx_yes:
                resume_task(tid, pid, actor=bad_actor, human_approved=True, storage_dir=self.storage_dir)
            self.assertIsInstance(ctx_yes.exception, TaskAuthorityError)
            self.assertEqual(ctx_yes.exception.http_status, 403)

            with self.assertRaises(PermissionError) as ctx_no:
                resume_task(tid, pid, actor=bad_actor, human_approved=False, storage_dir=self.storage_dir)
            self.assertIsInstance(ctx_no.exception, TaskAuthorityError)
            self.assertEqual(ctx_no.exception.http_status, 403)

        # Reviewer also cannot approve author confirmation gate
        with self.assertRaises(TaskAuthorityError):
            resume_task(tid, pid, actor='reviewer', human_approved=True, storage_dir=self.storage_dir)

        # Task must STILL be in awaiting_human
        fetched = get_task_v4(tid, pid, storage_dir=self.storage_dir)
        self.assertEqual(fetched['status'], 'awaiting_human')
        self.assertFalse(fetched['human_confirmation']['confirmed'])

    # ------------------------------------------------------------------
    # 4. Remaining States: `failed` -> `recoverable` -> `running` AND `cancelled`
    # ------------------------------------------------------------------

    def test_failed_state_recovery_and_cancelled_terminal_state(self) -> None:
        pid = 'proj_fail_cancel'
        # Task 1: fails at step 3, then recovers with 0 duplicate executions of steps 1 & 2
        t1 = create_and_plan_task(
            pid,
            '测试失败状态与 WAL 恢复',
            _sample_clinical_manuscript_v1(),
            discipline='clinical',
            storage_dir=self.storage_dir,
        )
        failed = advance_or_execute_task(
            t1['task_id'],
            pid,
            simulate_failure_at_step=STEP_3_TICKET_SYNC_V2,
            storage_dir=self.storage_dir,
        )
        self.assertEqual(failed['status'], 'failed')
        self.assertEqual(failed['status_label_zh'], '失败')
        self.assertEqual(failed['completed_steps'], [STEP_1_QUALITY_V2, STEP_2_EXPERT_COLLAB_V2])
        self.assertTrue(failed['failure_detail'])
        self.assertTrue(failed['recovery_state']['resumable'])

        recovered = resume_task(t1['task_id'], pid, actor='author', human_approved=False, storage_dir=self.storage_dir)
        self.assertEqual(recovered['status'], 'awaiting_human')
        self.assertEqual(recovered['recovery_state']['duplicate_executions'], 0)
        self.assertIn(STEP_1_QUALITY_V2, recovered['recovery_state']['reused_steps'])
        self.assertIn(STEP_2_EXPERT_COLLAB_V2, recovered['recovery_state']['reused_steps'])
        # Audit log reflects failed -> recoverable -> running -> awaiting_human
        transitions = [(e['from_status'], e['to_status']) for e in recovered['task_audit_log']]
        self.assertIn(('failed', 'recoverable'), transitions)
        self.assertIn(('recoverable', 'running'), transitions)

        # Task 2: initial_status='awaiting_human' -> pause_task -> cancel_task
        t2 = create_and_plan_task(
            pid,
            '测试取消终态',
            _sample_clinical_manuscript_v1(),
            discipline='clinical',
            initial_status='awaiting_human',
            storage_dir=self.storage_dir,
        )
        self.assertEqual(t2['status'], 'awaiting_human')
        p2 = pause_task(t2['task_id'], pid, actor='author', reason='暂缓审查', storage_dir=self.storage_dir)
        self.assertEqual(p2['status'], 'paused')
        c2 = cancel_task(t2['task_id'], pid, 'author', '作者撤回该批次任务', storage_dir=self.storage_dir)
        self.assertEqual(c2['status'], 'cancelled')
        self.assertEqual(c2['status_label_zh'], '已取消')
        self.assertEqual(c2['cancel_reason'], '作者撤回该批次任务')
        self.assertFalse(c2['recovery_state']['resumable'])
        with self.assertRaises(InvalidTaskTransitionError):
            advance_or_execute_task(t2['task_id'], pid, storage_dir=self.storage_dir)

    # ------------------------------------------------------------------
    # 5. Strict Cross-Project Isolation
    # ------------------------------------------------------------------

    def test_strict_cross_project_isolation(self) -> None:
        t_alpha = create_and_plan_task(
            'proj_alpha',
            'Alpha 机密项目任务',
            _sample_clinical_manuscript_v1(),
            discipline='clinical',
            storage_dir=self.storage_dir,
        )
        tid = t_alpha['task_id']
        advance_or_execute_task(tid, 'proj_alpha', pause_after_step=1, storage_dir=self.storage_dir)

        # Project Beta CANNOT read, advance, resume, pause, or cancel Alpha's task
        with self.assertRaises(KeyError):
            get_task_v4(tid, 'proj_beta', storage_dir=self.storage_dir)
        with self.assertRaises(KeyError):
            advance_or_execute_task(tid, 'proj_beta', storage_dir=self.storage_dir)
        with self.assertRaises(KeyError):
            resume_task(tid, 'proj_beta', actor='author', human_approved=True, storage_dir=self.storage_dir)
        with self.assertRaises(KeyError):
            pause_task(tid, 'proj_beta', actor='author', storage_dir=self.storage_dir)
        with self.assertRaises(KeyError):
            cancel_task(tid, 'proj_beta', actor='author', storage_dir=self.storage_dir)

        # Listing tasks or follow-ups in Project Beta returns 0 records
        self.assertEqual(list_tasks_v4('proj_beta', storage_dir=self.storage_dir), [])
        beta_fup = compute_proactive_followups_v4('proj_beta', storage_dir=self.storage_dir)
        self.assertEqual(beta_fup['total_followups'], 0)
        self.assertEqual(beta_fup['followups'], [])

    # ------------------------------------------------------------------
    # 6. Append-Only Audit Chain & Tamper Detection
    # ------------------------------------------------------------------

    def test_audit_chain_triggers_and_tamper_detection(self) -> None:
        pid = 'proj_audit_tamper'
        t = create_and_plan_task(
            pid,
            '审计链防篡改验证',
            _sample_clinical_manuscript_v1(),
            discipline='clinical',
            storage_dir=self.storage_dir,
        )
        advance_or_execute_task(t['task_id'], pid, pause_after_step=1, storage_dir=self.storage_dir)

        chain_ok = verify_task_audit_chain(pid, storage_dir=self.storage_dir)
        self.assertTrue(chain_ok['valid'])
        self.assertGreaterEqual(chain_ok['checked'], 5)

        # SQLite triggers MUST block direct UPDATE and DELETE on task_audit_log_v4
        conn = sqlite3.connect(self.store.path)
        try:
            with self.assertRaises(sqlite3.DatabaseError):
                conn.execute("UPDATE task_audit_log_v4 SET note = 'tampered' WHERE seq = 1")
            with self.assertRaises(sqlite3.DatabaseError):
                conn.execute("DELETE FROM task_audit_log_v4 WHERE seq = 1")

            # Simulate out-of-band tampering (drop trigger + mutate row) -> verify_task_audit_chain catches it!
            conn.execute('DROP TRIGGER trg_task_audit_v4_no_update')
            conn.execute("UPDATE task_audit_log_v4 SET note = 'forged_note' WHERE seq = 1")
            conn.commit()
        finally:
            conn.close()

        chain_bad = verify_task_audit_chain(pid, storage_dir=self.storage_dir)
        self.assertFalse(chain_bad['valid'])
        self.assertGreaterEqual(len(chain_bad['broken_entries']), 1)
        self.assertFalse(chain_bad['broken_entries'][0]['entry_hash_match'])

    # ------------------------------------------------------------------
    # 7. Proactive State-Driven Follow-ups (100% Real DB State Only)
    # ------------------------------------------------------------------

    def test_proactive_followups_strictly_derived_from_real_db_state(self) -> None:
        pid = 'proj_followups_real'

        # Empty project MUST have 0 followups (zero fake background reminders)
        empty = compute_proactive_followups_v4(pid, storage_dir=self.storage_dir)
        self.assertEqual(empty['schema'], SCHEMA_PROACTIVE_FOLLOWUPS_V4)
        self.assertEqual(empty['total_followups'], 0)
        self.assertEqual(
            empty['honesty_flags'],
            {
                'derived_from_real_db_state_only': True,
                'fake_background_tasks': False,
                'unauthorized_outbound_messages': False,
                'auto_author_confirmation': False,
            },
        )

        # 1) Create & run Task A to `awaiting_human` (also creates real Ticket V2 items + blockers!)
        t_a = create_and_plan_task(
            pid,
            '主稿件质量审查与工单闭环',
            _sample_clinical_manuscript_v1(),
            discipline='clinical',
            storage_dir=self.storage_dir,
        )
        advance_or_execute_task(t_a['task_id'], pid, storage_dir=self.storage_dir)

        # 2) Record a real manuscript revision WITHOUT targeted recheck -> triggers invalidated evidence reminder!
        rev_res = record_task_revision_impact_v4(
            t_a['task_id'],
            pid,
            _sample_clinical_manuscript_v2_revised(),
            run_targeted_recheck=False,
            storage_dir=self.storage_dir,
        )
        self.assertTrue(rev_res['evidence_invalidated'])

        # 3) Create Task B and simulate interrupt at step 1 -> `recoverable`
        t_b = create_and_plan_task(
            pid,
            '可恢复中断任务',
            _sample_clinical_manuscript_v1(),
            discipline='clinical',
            storage_dir=self.storage_dir,
        )
        advance_or_execute_task(
            t_b['task_id'],
            pid,
            simulate_interrupt_after_step=STEP_1_QUALITY_V2,
            storage_dir=self.storage_dir,
        )

        # 4) Also create an explicit disputed / critical ticket in workspace DB
        t_store = TicketWorkflowStoreV2(self.store.paths['workspace_v2'])
        t_store.create_ticket(
            project_id=pid,
            manuscript_key='custom_ms',
            title='样本量与因果推断高风险分歧',
            risk_level='critical',
            status='Counter Review',
            section='Discussion',
            paragraph_id='p4',
            counter_evidence=[{'source': 'independent_counter_reviewer', 'note': '回顾性队列不可做因果推断'}],
            actor='system',
        )

        # Now compute proactive followups -> ALL 5 real categories must appear!
        fup = compute_proactive_followups_v4(pid, storage_dir=self.storage_dir)
        counts = fup['counts_by_category']
        self.assertGreaterEqual(counts['pending_author_tickets'], 1)
        self.assertEqual(counts['tasks_awaiting_human'], 1)
        self.assertGreaterEqual(counts['revision_impact_unrechecked'], 1)
        self.assertGreaterEqual(counts['unresolved_quality_blockers'], 1)
        self.assertEqual(counts['interrupted_tasks_resumable'], 1)
        self.assertTrue(fup['honesty_flags']['derived_from_real_db_state_only'])
        self.assertFalse(fup['honesty_flags']['fake_background_tasks'])
        self.assertFalse(fup['honesty_flags']['unauthorized_outbound_messages'])
        self.assertFalse(fup['honesty_flags']['auto_author_confirmation'])

        # Run targeted recheck + complete Task A + cancel Task B -> those task reminders disappear!
        record_task_revision_impact_v4(
            t_a['task_id'],
            pid,
            _sample_clinical_manuscript_v2_revised(),
            run_targeted_recheck=True,
            storage_dir=self.storage_dir,
        )
        resume_task(t_a['task_id'], pid, actor='author', human_approved=True, storage_dir=self.storage_dir)
        cancel_task(t_b['task_id'], pid, actor='author', reason='cleanup', storage_dir=self.storage_dir)

        fup_after = compute_proactive_followups_v4(pid, storage_dir=self.storage_dir)
        self.assertEqual(fup_after['counts_by_category']['tasks_awaiting_human'], 0)
        self.assertEqual(fup_after['counts_by_category']['interrupted_tasks_resumable'], 0)
        self.assertEqual(fup_after['counts_by_category']['revision_impact_unrechecked'], 0)

    # ------------------------------------------------------------------
    # 8. Governed Experience Sedimentation & Author-Only Rollback
    # ------------------------------------------------------------------

    def test_governed_experience_overview_invariants_and_rollback(self) -> None:
        pid_a = 'proj_exp_alpha'
        pid_b = 'proj_exp_beta'

        # Record project-isolated decision memory in Alpha
        mem_store = ResearchDecisionMemoryStore(self.store.paths['workspace_v2'])
        fp = mem_store.compute_issue_fingerprint(
            section='Discussion',
            rule_ids=['CLIN_CAUSAL_01'],
            verbatim_quote='proves causal reduction',
            title='因果措辞过强',
        )
        mem_rec = mem_store.record_decision(
            pid_a,
            issue_fingerprint=fp,
            author_action='adopted_revision',
            rule_ids=['CLIN_CAUSAL_01'],
            ticket_id='tkt_demo_001',
            adopted_evidence=[{'paragraph_id': 'p4', 'note': '改为相关性表述'}],
            rule_effectiveness='validated_useful',
            rationale='作者采纳保守措辞修订',
        )

        # Submit a model-proposed candidate rule bound to Alpha (attempting status=active, enabled=True!)
        cand = register_project_candidate_rule_v4(
            pid_a,
            _sample_candidate_rule('CS_CUSTOM_LEAK_GUARD_V4'),
            origin='model_proposed',
            proposer='model',
            notes='从复盘中沉淀的数据泄漏防线候选规则',
            storage_dir=self.storage_dir,
        )
        self.assertEqual(cand['status'], 'candidate')
        self.assertFalse(cand['enabled'])

        # Inspect governed overview for Alpha BEFORE regression & approval
        ov_before = get_governed_experience_overview_v4(pid_a, storage_dir=self.storage_dir)
        self.assertEqual(ov_before['schema'], SCHEMA_GOVERNED_EXPERIENCE_V4)
        self.assertEqual(ov_before['decision_memory_count'], 1)
        self.assertEqual(ov_before['candidate_rule_count'], 1)
        self.assertEqual(ov_before['unapproved_in_production_count'], 0)
        self.assertFalse(ov_before['governance_invariants']['external_training_allowed'])
        self.assertFalse(ov_before['governance_invariants']['cross_project_sharing_allowed'])
        self.assertTrue(ov_before['governance_invariants']['unapproved_cannot_enter_production'])

        cand_view = next(r for r in ov_before['records'] if r['record_type'] == 'candidate_rule')
        self.assertFalse(cand_view['in_production'])
        self.assertEqual(cand_view['human_approval_status'], 'awaiting_human_approval')
        self.assertEqual(cand_view['ab_regression_gate']['status'], 'not_run')
        self.assertTrue(cand_view['ab_regression_gate']['unapproved_cannot_enter_production'])

        # Strict isolation: Project Beta sees ZERO of Alpha's decision memory or Alpha's bound candidate!
        ov_beta = get_governed_experience_overview_v4(pid_b, storage_dir=self.storage_dir)
        self.assertEqual(ov_beta['total_records'], 0)

        # Model CANNOT rollback experience or rules (HTTP 403 PermissionError)
        with self.assertRaises(TaskAuthorityError):
            rollback_experience_or_rule_v4(
                pid_a,
                'decision_memory',
                mem_rec['memory_id'],
                actor='model',
                reason='unauthorized',
                storage_dir=self.storage_dir,
            )

        # Project Beta CANNOT rollback Alpha's decision memory or candidate rule (KeyError)
        with self.assertRaises(KeyError):
            rollback_experience_or_rule_v4(
                pid_b,
                'decision_memory',
                mem_rec['memory_id'],
                actor='author',
                reason='cross project attempt',
                storage_dir=self.storage_dir,
            )
        with self.assertRaises(KeyError):
            rollback_experience_or_rule_v4(
                pid_b,
                'candidate_rule',
                cand['candidate_id'],
                actor='author',
                reason='cross project candidate attempt',
                storage_dir=self.storage_dir,
            )

        # Run A/B regression tests & approve candidate rule as author -> enters production!
        q_store = QualityRuleStore(self.store.paths['quality_rules'])
        reg = q_store.run_candidate_regression_tests(cand['candidate_id'])
        self.assertTrue(reg['passed'])
        promoted = q_store.approve_candidate_rule(cand['candidate_id'], reviewer='author', note='回归全通过，批准生效')
        self.assertTrue(promoted['enabled'])

        ov_active = get_governed_experience_overview_v4(pid_a, storage_dir=self.storage_dir)
        cand_active = next(r for r in ov_active['records'] if r['record_type'] == 'candidate_rule')
        self.assertTrue(cand_active['in_production'])
        self.assertEqual(cand_active['human_approval_status'], 'approved_by_author')
        self.assertTrue(cand_active['ab_regression_gate']['passed'])

        # Author rolls back BOTH the promoted candidate rule AND the decision memory record!
        rb_rule = rollback_experience_or_rule_v4(
            pid_a,
            'candidate_rule',
            cand['candidate_id'],
            actor='author',
            reason='发现在特定领域误报偏高，撤回生产生效',
            storage_dir=self.storage_dir,
        )
        self.assertTrue(rb_rule['rolled_back'])
        self.assertFalse(rb_rule['new_state']['production_rule_enabled'])
        self.assertFalse(q_store.get_rule(cand['rule_id'])['enabled'])

        rb_mem = rollback_experience_or_rule_v4(
            pid_a,
            'decision_memory',
            mem_rec['memory_id'],
            actor='author',
            reason='复盘后撤销该条项目经验标注',
            storage_dir=self.storage_dir,
        )
        self.assertTrue(rb_mem['rolled_back'])

        ov_final = get_governed_experience_overview_v4(pid_a, storage_dir=self.storage_dir)
        self.assertEqual(ov_final['rolled_back_count'], 2)
        for rec in ov_final['records']:
            self.assertTrue(rec['rollback_action']['rolled_back'])
            self.assertEqual(rec['human_approval_status'], 'rolled_back')
            self.assertFalse(rec['in_production'])
            self.assertFalse(rec['external_training_allowed'])
            self.assertFalse(rec['cross_project_sharing_allowed'])
        self.assertGreaterEqual(len(ov_final['governance_log']), 3)


if __name__ == '__main__':
    unittest.main()
