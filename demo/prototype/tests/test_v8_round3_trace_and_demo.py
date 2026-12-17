# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Comprehensive unit & integration tests for LunHeng V8.0 Round 3 Direction C Backend:
- Real CC BY 4.0 Open-Paper Loader & SHA-256 Verification
- Agent Trace Explorer (`build_agent_trace_explorer`)
- 10-Element Explainable Scientific Judgment Panel (`build_scientific_judgment_panel_v3`)
- Runtime Efficiency Audit & Read-Only Document Hash Cache (`audit_agent_runtime_efficiency`, `ReadOnlyDocumentHashCache`)
- Demo Observability WAL Ledger (`DemoRunRecorder`)
- 12-Act Real Open-Paper Guided Demo across all 4 Resilience Modes (`run_12act_real_paper_demo`)
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

DEMO_ROOT = Path(__file__).resolve().parents[2]
WORKTREE_ROOT = DEMO_ROOT.parent
if str(DEMO_ROOT) not in sys.path:
    sys.path.insert(0, str(DEMO_ROOT))

from prototype.agent_trace_observability_v3 import (
    INDEPENDENCE_INSUFFICIENT_LABEL,
    SCHEMA_AGENT_TRACE_EXPLORER_V8,
    SCHEMA_DEMO_RECEIPT_V8,
    SCHEMA_DEMO_RUN_V8,
    SCHEMA_JUDGMENT_PANEL_V8,
    SCHEMA_RUNTIME_EFFICIENCY_V8,
    VALID_DEMO_MODES,
    DemoRunRecorder,
    ReadOnlyDocumentHashCache,
    audit_agent_runtime_efficiency,
    build_agent_trace_explorer,
    build_judgment_panels_batch_v3,
    build_scientific_judgment_panel_v3,
    get_demo_session,
    list_demo_sessions,
    list_real_open_papers,
    load_real_open_paper,
    run_12act_real_paper_demo,
)
from prototype.expert_collaboration_v2 import (
    execute_expert_collaboration_v2,
    resume_expert_run_v2,
)
from prototype.quality_rules import QualityRuleStore
from prototype.scientific_quality_v2 import analyze_scientific_quality_v2
from prototype.ticket_workflow_v2 import TicketWorkflowStoreV2

REQUIRED_10_PANEL_FIELDS = (
    'original_claim',
    'triggered_rules',
    'verbatim_text_evidence',
    'supporting_evidence',
    'counter_evidence',
    'expert_opinions',
    'expert_independence',
    'uncertainty',
    'judgment_basis',
    'human_confirmation_required',
)


class TestRealOpenPaperLoader(unittest.TestCase):
    def test_list_real_open_papers_includes_qasper_and_scifact(self) -> None:
        papers = list_real_open_papers()
        ids = {p['paper_id'] for p in papers}
        self.assertIn('qasper_2021', ids)
        self.assertIn('scifact_2020', ids)
        for p in papers:
            self.assertEqual(p['license'], 'CC BY 4.0')
            self.assertTrue(p['normalized_json_exists'])
            self.assertTrue(p['pdf_exists'])

    def test_load_qasper_verifies_pdf_sha256_and_cc_by_4(self) -> None:
        loaded = load_real_open_paper('qasper_2021')
        attr = loaded['attribution']
        self.assertEqual(attr['acl_id'], '2021.naacl-main.365')
        self.assertEqual(attr['doi'], '10.18653/v1/2021.naacl-main.365')
        self.assertEqual(attr['license'], 'CC BY 4.0')
        self.assertTrue(attr['pdf_sha256_verified'])
        self.assertTrue(attr['original_pdf_unmodified'])
        self.assertEqual(len(attr['source_pdf_sha256']), 64)
        self.assertEqual(len(attr['normalized_json_sha256']), 64)
        self.assertEqual(attr['paragraph_count'], 12)
        self.assertGreater(attr['total_text_chars'], 40000)

    def test_load_scifact_verifies_pdf_sha256_and_cc_by_4(self) -> None:
        loaded = load_real_open_paper('scifact_2020')
        attr = loaded['attribution']
        self.assertEqual(attr['acl_id'], '2020.emnlp-main.609')
        self.assertEqual(attr['license'], 'CC BY 4.0')
        self.assertTrue(attr['pdf_sha256_verified'])
        self.assertEqual(attr['paragraph_count'], 17)

    def test_load_invalid_paper_id_raises(self) -> None:
        with self.assertRaises(ValueError):
            load_real_open_paper('nonexistent_paper_9999')


class TestAgentTraceExplorer(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.qasper = load_real_open_paper('qasper_2021')['document']

    def test_trace_explorer_full_fields_from_real_engines(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            sdir = Path(td)
            rs = QualityRuleStore(sdir / 'qr.sqlite3')
            ts = TicketWorkflowStoreV2(sdir / 'ws.sqlite3')
            exp_db = sdir / 'exp.sqlite3'

            q = analyze_scientific_quality_v2(self.qasper, rule_store=rs, project_id='tr_proj')
            ex = execute_expert_collaboration_v2(
                research_question='QASPER 方法透明度、统计与结论边界审稿',
                issue='复现性与数据切分核查',
                document=self.qasper,
                discipline=q['discipline'],
                study_type=q['study_type'],
                risk_level='high',
                db_path=exp_db,
            )
            ts.create_tickets_from_quality_and_experts('tr_proj', 'qasper_v1', q, expert_result=ex)

            trace = build_agent_trace_explorer(
                quality_result=q,
                expert_result=ex,
                ticket_store=ts,
                project_id='tr_proj',
                manuscript_key='qasper_v1',
            )
            self.assertEqual(trace['schema'], SCHEMA_AGENT_TRACE_EXPLORER_V8)
            for key in (
                'task_goal',
                'task_decomposition',
                'dynamic_routing',
                'dag_dependencies',
                'execution_order',
                'tool_calls',
                'evidence_retrieval',
                'counter_review_stages',
                'conflict_adjudication',
                'failures_and_retries',
                'model_telemetry',
                'final_output_summary',
            ):
                self.assertIn(key, trace)

            # Dynamic routing explicitly marks unselected experts as `not_executed`
            dr = trace['dynamic_routing']
            self.assertGreaterEqual(dr['selected_count'], 3)
            self.assertGreaterEqual(dr['unselected_count'], 1)
            for u in dr['unselected_experts']:
                self.assertEqual(u['status'], 'not_executed')

            # Kahn DAG dependencies
            dag = trace['dag_dependencies']
            self.assertTrue(dag['cycle_free'])
            self.assertTrue(dag['dag_valid'])
            self.assertGreaterEqual(len(dag['parallel_layers']), 2)
            self.assertGreaterEqual(len(dag['nodes']), 3)

            # Wave-by-wave execution & real tools
            self.assertGreaterEqual(trace['execution_order']['wave_count'], 2)
            self.assertGreater(trace['tool_calls']['total_tool_calls'], 0)
            self.assertGreater(len(trace['tool_calls']['invocations']), 0)

            # All 5 counter-review stages present and completed
            cr_stages = trace['counter_review_stages']
            self.assertTrue(cr_stages['triggered'])
            self.assertEqual(len(cr_stages['stages']), 5)
            self.assertEqual(len(cr_stages['stages_completed']), 5)
            self.assertEqual(cr_stages['independence_audit']['independence_label_zh'], INDEPENDENCE_INSUFFICIENT_LABEL)

            # Non-majority conflict adjudication
            adj = trace['conflict_adjudication']
            self.assertFalse(adj['majority_vote_used'])
            self.assertEqual(adj['adjudication_method'], 'evidence_weighted_non_majority')

            # Honest offline model telemetry
            mt = trace['model_telemetry']
            self.assertEqual(mt['model_call_status'], 'not_called_offline')
            self.assertFalse(mt['model_succeeded'])
            self.assertIsNone(mt['actual_tokens'])
            self.assertIsNone(mt['actual_cost_usd'])
            self.assertIsNone(mt['actual_model_used'])

            # Final summary epistemic boundaries
            fs = trace['final_output_summary']
            self.assertFalse(fs['auto_ticket_closure'])
            self.assertFalse(fs['predicts_acceptance'])
            self.assertTrue(fs['audit_chain_valid'])

    def test_trace_explorer_hydrates_from_stored_wal_run_id(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            exp_db = Path(td) / 'exp.sqlite3'
            ex = execute_expert_collaboration_v2(
                research_question='WAL hydration check',
                issue='statistical & design check',
                document=self.qasper,
                discipline='engineering_cs',
                study_type='ml_benchmark',
                risk_level='high',
                db_path=exp_db,
            )
            hydrated = build_agent_trace_explorer(
                expert_run_id=ex['run_id'],
                expert_db_path=exp_db,
            )
            self.assertEqual(hydrated['run_id'], ex['run_id'])
            self.assertTrue(hydrated['dag_dependencies']['cycle_free'])
            self.assertEqual(len(hydrated['counter_review_stages']['stages_completed']), 5)

    def test_trace_explorer_model_402_failure_never_marked_success(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            exp_db = Path(td) / 'exp.sqlite3'
            ex = execute_expert_collaboration_v2(
                research_question='402 honesty check',
                issue='model failure handling',
                document=self.qasper,
                discipline='engineering_cs',
                study_type='ml_benchmark',
                risk_level='high',
                db_path=exp_db,
                simulate_model_failure={
                    'error_code': 'insufficient_balance',
                    'http_status': 402,
                    'message': 'HTTP 402 insufficient balance',
                },
            )
            trace = build_agent_trace_explorer(expert_result=ex)
            mt = trace['model_telemetry']
            self.assertEqual(mt['model_call_status'], 'model_unavailable')
            self.assertFalse(mt['model_succeeded'])
            self.assertIsNone(mt['actual_tokens'])
            self.assertIsNone(mt['actual_cost_usd'])
            self.assertIsNone(mt['actual_model_used'])
            self.assertTrue(any(f.get('http_status') == 402 for f in mt['failure_details']))
            self.assertTrue(trace['failures_and_retries']['degraded'])

    def test_trace_explorer_wal_pause_resume_and_retry(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            exp_db = Path(td) / 'exp.sqlite3'
            paused = execute_expert_collaboration_v2(
                research_question='针对 QASPER 论文执行研究设计、统计显著性、透明度与可复现性审查',
                issue='实验设计、基线公平性、数据划分与统计报告核查',
                document=self.qasper,
                discipline='engineering_cs',
                study_type='ml_benchmark',
                risk_level='high',
                budget={'max_experts': 5, 'max_tool_calls': 24, 'max_model_calls': 0, 'max_retries': 1, 'max_wall_s': 60.0},
                db_path=exp_db,
                pause_after_wave=1,
                inject_step_failure={'expert_id': 'research_design_expert', 'fail_times': 1},
            )
            self.assertEqual(paused['status'], 'paused')
            resumed = resume_expert_run_v2(paused['run_id'], document=self.qasper, db_path=exp_db)
            trace = build_agent_trace_explorer(expert_result=resumed)
            self.assertTrue(trace['execution_order']['resumed_from_wal'])
            self.assertGreaterEqual(len(trace['execution_order']['reused_completed_steps']), 1)
            self.assertGreaterEqual(trace['failures_and_retries']['retry_count'], 1)
            self.assertGreaterEqual(trace['failures_and_retries']['failure_count'], 1)


class TestScientificJudgmentPanelV3(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.qasper = load_real_open_paper('qasper_2021')['document']
        cls.tmp = tempfile.TemporaryDirectory()
        sdir = Path(cls.tmp.name)
        cls.rs = QualityRuleStore(sdir / 'qr.sqlite3')
        cls.ts = TicketWorkflowStoreV2(sdir / 'ws.sqlite3')
        cls.quality = analyze_scientific_quality_v2(cls.qasper, rule_store=cls.rs, project_id='jp_proj')
        cls.expert = execute_expert_collaboration_v2(
            research_question='QASPER 深度审查',
            issue='复现性与基线公平性核查',
            document=cls.qasper,
            discipline=cls.quality['discipline'],
            study_type=cls.quality['study_type'],
            risk_level='high',
            db_path=sdir / 'exp.sqlite3',
        )
        cls.ts.create_tickets_from_quality_and_experts('jp_proj', 'qasper_v1', cls.quality, expert_result=cls.expert)
        cls.tickets = cls.ts.list_tickets('jp_proj', manuscript_key='qasper_v1')

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmp.cleanup()

    def _assert_panel_invariants(self, panel: dict) -> None:
        self.assertEqual(panel['schema'], SCHEMA_JUDGMENT_PANEL_V8)
        self.assertFalse(panel['hidden_chain_of_thought_fabricated'])
        self.assertTrue(panel['auditable_evidence_only'])
        self.assertFalse(panel['auto_rewrite_applied'])
        self.assertFalse(panel['misconduct_claimed'])
        for field in REQUIRED_10_PANEL_FIELDS:
            self.assertIn(field, panel, f'Missing mandatory judgment panel element: {field}')
        self.assertGreaterEqual(len(panel['triggered_rules']), 1)
        for tr in panel['triggered_rules']:
            self.assertTrue(tr.get('rule_id'))
            self.assertTrue(tr.get('version'))
            self.assertTrue(tr.get('discipline'))
            self.assertTrue(tr.get('source_basis'))
        self.assertGreaterEqual(len(panel['expert_opinions']), 1)
        for op in panel['expert_opinions']:
            for k in ('expert_id', 'role', 'stance', 'confidence'):
                self.assertIn(k, op)
        self.assertFalse(panel['expert_independence']['independence_verified'])
        self.assertEqual(panel['expert_independence']['independence_label_zh'], INDEPENDENCE_INSUFFICIENT_LABEL)
        self.assertFalse(panel['uncertainty']['raw_data_verified'])
        self.assertGreaterEqual(len(panel['uncertainty']['unknowns']), 1)
        self.assertFalse(panel['judgment_basis']['hidden_chain_of_thought_fabricated'])
        self.assertTrue(panel['judgment_basis']['auditable_evidence_only'])
        self.assertFalse(panel['judgment_basis']['majority_vote_used'])
        self.assertTrue(panel['human_confirmation_required']['required'])
        self.assertTrue(panel['human_confirmation_required']['cannot_auto_close'])
        self.assertGreaterEqual(len(panel['human_confirmation_required']['author_checklist']), 2)

    def test_panel_all_10_elements_for_quality_finding(self) -> None:
        rule_ev = next(r for r in self.quality['rule_evaluations'] if r.get('evidence_locators'))
        panel = build_scientific_judgment_panel_v3(
            rule_ev,
            source_kind='quality_finding',
            document=self.qasper,
            quality_result=self.quality,
            expert_result=self.expert,
        )
        self._assert_panel_invariants(panel)
        self.assertEqual(panel['source_kind'], 'quality_finding')
        self.assertTrue(any(v['verified_verbatim'] for v in panel['verbatim_text_evidence']))

    def test_panel_for_claim_strength_item(self) -> None:
        claim = self.quality['claims']['claims'][0]
        panel = build_scientific_judgment_panel_v3(
            claim,
            document=self.qasper,
            quality_result=self.quality,
            expert_result=self.expert,
        )
        self._assert_panel_invariants(panel)
        self.assertEqual(panel['source_kind'], 'claim_strength')
        self.assertEqual(panel['original_claim']['strength_level'], claim['strength_level'])

    def test_panel_for_expert_conclusion(self) -> None:
        ex_out = self.expert['expert_outputs'][0]
        panel = build_scientific_judgment_panel_v3(
            ex_out,
            document=self.qasper,
            quality_result=self.quality,
            expert_result=self.expert,
        )
        self._assert_panel_invariants(panel)
        self.assertEqual(panel['source_kind'], 'expert_conclusion')

    def test_panel_for_ticket_v2_item(self) -> None:
        tk = next((t for t in self.tickets if t.get('paragraph_id')), self.tickets[0])
        panel = build_scientific_judgment_panel_v3(
            tk,
            document=self.qasper,
            quality_result=self.quality,
            expert_result=self.expert,
        )
        self._assert_panel_invariants(panel)
        self.assertEqual(panel['source_kind'], 'ticket')
        self.assertEqual(panel['item_id'], tk['ticket_id'])

    def test_panel_quarantines_fabricated_quote(self) -> None:
        fake_item = {
            'rule_id': 'ECS-BASE-003',
            'title': 'Fabricated quote test',
            'paragraph_id': 'PG1-P1',
            'verbatim_quote': 'THIS FABRICATED SENTENCE DOES NOT EXIST ANYWHERE IN QASPER 999999.',
        }
        panel = build_scientific_judgment_panel_v3(
            fake_item,
            document=self.qasper,
            quality_result=self.quality,
        )
        self._assert_panel_invariants(panel)
        fake_v = next(v for v in panel['verbatim_text_evidence'] if 'FABRICATED SENTENCE' in v['quote'])
        self.assertFalse(fake_v['verified_verbatim'])
        self.assertEqual(fake_v['verification_method'], 'verbatim_mismatch_quarantined')

    def test_judgment_panels_batch_v3(self) -> None:
        panels = build_judgment_panels_batch_v3(
            self.tickets,
            document=self.qasper,
            quality_result=self.quality,
            expert_result=self.expert,
            limit=4,
        )
        self.assertEqual(len(panels), min(4, len(self.tickets)))
        for p in panels:
            self._assert_panel_invariants(p)


class TestRuntimeEfficiencyAndCache(unittest.TestCase):
    def test_readonly_hash_cache_immutability_and_forbidden_namespaces(self) -> None:
        cache = ReadOnlyDocumentHashCache(max_entries=4)
        doc = {'manuscript': {'title': 'T', 'paragraphs': [{'id': 'p1', 'text': 'hello world'}]}}
        calls = {'n': 0}

        def _compute() -> dict:
            calls['n'] += 1
            return {'result': [1, 2, 3], 'nested': {'ok': True}}

        v1, hit1, _ = cache.get_or_compute(doc, 'quality_readonly', _compute)
        self.assertFalse(hit1)
        self.assertEqual(calls['n'], 1)
        v1['nested']['ok'] = False  # Attempt caller mutation

        v2, hit2, _ = cache.get_or_compute(doc, 'quality_readonly', _compute)
        self.assertTrue(hit2)
        self.assertEqual(calls['n'], 1)
        self.assertTrue(v2['nested']['ok'])  # Immutability preserved!

        with self.assertRaises(ValueError):
            cache.put(doc, 'ticket_state', {'bad': True})
        with self.assertRaises(ValueError):
            cache.get(doc, 'independent_counter_review_bypass')

        stats = cache.stats()
        self.assertEqual(stats['hits'], 1)
        self.assertEqual(stats['misses'], 1)
        self.assertTrue(stats['read_only_enforced'])
        self.assertFalse(stats['mutable_state_cached'])
        self.assertTrue(stats['counter_review_bypass_blocked'])

    def test_audit_agent_runtime_efficiency_real_qasper(self) -> None:
        doc = load_real_open_paper('qasper_2021')['document']
        with tempfile.TemporaryDirectory() as td:
            sdir = Path(td)
            rs = QualityRuleStore(sdir / 'qr.sqlite3')
            q = analyze_scientific_quality_v2(doc, rule_store=rs, project_id='eff_p')
            ex = execute_expert_collaboration_v2(
                research_question='针对 QASPER 论文执行研究设计、统计显著性、伦理透明度与可复现性审查',
                issue='并行专家波次、去重与增量复核效率审计',
                document=doc,
                discipline=q['discipline'],
                study_type=q['study_type'],
                risk_level='high',
                db_path=sdir / 'exp.sqlite3',
            )
            audit = audit_agent_runtime_efficiency(
                document=doc,
                quality_result=q,
                expert_result=ex,
                rule_store=rs,
                project_id='eff_p',
            )
            self.assertEqual(audit['schema'], SCHEMA_RUNTIME_EFFICIENCY_V8)
            self.assertTrue(audit['all_invariants_passed'])
            self.assertTrue(audit['duplicate_invocation_audit']['zero_duplicate_invocations'])
            self.assertEqual(audit['duplicate_invocation_audit']['duplicate_invocation_count'], 0)
            self.assertTrue(audit['parallel_wave_audit']['parallel_utilization_verified'])
            self.assertGreaterEqual(audit['parallel_wave_audit']['executed_parallel_waves_count'], 1)
            self.assertTrue(audit['incremental_recheck_audit']['evidence_completeness_verified'])
            self.assertGreaterEqual(
                audit['incremental_recheck_audit']['followup_untouched_section_edit']['carried_forward_rules_count'],
                1,
            )
            self.assertTrue(audit['readonly_hash_cache_audit']['cold_miss_verified'])
            self.assertTrue(audit['readonly_hash_cache_audit']['warm_hit_verified'])
            self.assertTrue(audit['readonly_hash_cache_audit']['payload_equivalence_verified'])
            self.assertTrue(audit['readonly_hash_cache_audit']['read_only_mutation_safe'])
            self.assertTrue(audit['epistemic_safeguards']['independent_counter_review_preserved'])
            self.assertFalse(audit['epistemic_safeguards']['counter_review_bypassed'])


class TestDemoRunRecorder(unittest.TestCase):
    def test_recorder_wal_persist_query_and_hash_chain(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / 'v8_demo_runs.sqlite3'
            rec = DemoRunRecorder(db)
            s1 = rec.record_session(
                session_id='sess_001',
                paper_id='qasper_2021',
                execution_mode='normal_offline_deterministic',
                status='completed',
                steps=[{'act': 1, 'status': 'PASS'}],
                actual_tools=['scientific_quality_v2'],
                elapsed_ms=123.4,
                actual_model_status='not_called_offline',
                errors=[],
                final_report='# Report 1',
            )
            s2 = rec.record_session(
                session_id='sess_002',
                paper_id='qasper_2021',
                execution_mode='model_unavailable_402',
                status='completed_degraded',
                steps=[{'act': 1, 'status': 'PASS'}],
                actual_tools=['expert_collaboration_v2'],
                elapsed_ms=234.5,
                actual_model_status='model_unavailable',
                errors=[{'http_status': 402}],
                final_report='# Report 2',
            )
            self.assertEqual(s2['prev_hash'], s1['record_sha256'])
            fetched = get_demo_session('sess_001', db_path=db)
            self.assertIsNotNone(fetched)
            self.assertEqual(fetched['final_report'], '# Report 1')
            self.assertIsNone(fetched['actual_tokens'])
            self.assertIsNone(fetched['actual_cost_usd'])

            listed = list_demo_sessions(execution_mode='model_unavailable_402', db_path=db)
            self.assertEqual(len(listed), 1)
            self.assertEqual(listed[0]['session_id'], 'sess_002')

            chain = rec.verify_ledger_chain()
            self.assertTrue(chain['valid'])
            self.assertEqual(chain['checked'], 2)

    def test_recorder_append_only_triggers_block_update_and_delete(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / 'v8_demo_runs.sqlite3'
            rec = DemoRunRecorder(db)
            rec.record_session(
                session_id='sess_immutable',
                paper_id='qasper_2021',
                execution_mode='normal_offline_deterministic',
                status='completed',
                steps=[{'act': 1, 'status': 'PASS'}],
                actual_tools=[],
                elapsed_ms=10.0,
                actual_model_status='not_called_offline',
                errors=[],
                final_report='# Immutable',
            )
            conn = sqlite3.connect(str(db))
            try:
                with self.assertRaises(sqlite3.DatabaseError):
                    conn.execute("UPDATE v8_demo_sessions SET status='tampered' WHERE session_id='sess_immutable'")
                with self.assertRaises(sqlite3.DatabaseError):
                    conn.execute("DELETE FROM v8_demo_sessions WHERE session_id='sess_immutable'")
            finally:
                conn.close()


class Test12ActRealPaperDemo(unittest.TestCase):
    def test_mode_1_normal_offline_deterministic(self) -> None:
        res = run_12act_real_paper_demo(mode='normal_offline_deterministic', paper_id='qasper_2021')
        self.assertEqual(res['schema'], SCHEMA_DEMO_RUN_V8)
        self.assertTrue(res['all_acts_passed'])
        self.assertEqual(res['passed_acts'], 12)
        self.assertEqual(res['total_acts'], 12)
        self.assertEqual(res['actual_model_status'], 'not_called_offline')
        self.assertFalse(res['model_succeeded'])
        self.assertIsNone(res['actual_tokens'])
        self.assertIsNone(res['actual_cost_usd'])
        self.assertEqual(res['external_network_calls'], 0)
        self.assertTrue(res['ticket_audit_chain']['valid'])
        self.assertTrue(res['demo_ledger_chain']['valid'])
        self.assertTrue(res['runtime_efficiency_audit']['all_invariants_passed'])
        # Act 9 hard gates verified
        act9 = next(a for a in res['acts'] if a['act'] == 9)
        self.assertTrue(act9['metrics']['agent_closure_blocked'])
        self.assertTrue(act9['metrics']['verbal_only_blocked'])
        # Act 11 predicts_acceptance=False verified
        act11 = next(a for a in res['acts'] if a['act'] == 11)
        self.assertFalse(act11['metrics']['predicts_acceptance'])
        self.assertIsNone(act11['metrics']['acceptance_probability'])

    def test_mode_2_network_degraded(self) -> None:
        res = run_12act_real_paper_demo(
            mode='network_degraded',
            paper_id='qasper_2021',
            run_efficiency_audit=False,
        )
        self.assertTrue(res['all_acts_passed'])
        self.assertEqual(res['passed_acts'], 12)
        self.assertEqual(res['status'], 'completed_degraded')
        self.assertEqual(res['external_network_calls'], 0)
        act1 = next(a for a in res['acts'] if a['act'] == 1)
        np = act1['metrics']['network_probe']
        self.assertEqual(np['cached_snapshot_fetch_status'], 'ok')
        self.assertEqual(np['simulated_outage_access_level'], 'unavailable_restricted')
        self.assertTrue(np['open_research_audit_chain_valid'])
        self.assertEqual(np['crashes'], 0)

    def test_mode_3_model_unavailable_402(self) -> None:
        res = run_12act_real_paper_demo(
            mode='model_unavailable_402',
            paper_id='qasper_2021',
            run_efficiency_audit=False,
        )
        self.assertTrue(res['all_acts_passed'])
        self.assertEqual(res['passed_acts'], 12)
        self.assertEqual(res['status'], 'completed_degraded')
        self.assertEqual(res['actual_model_status'], 'model_unavailable')
        self.assertFalse(res['model_succeeded'])
        self.assertIsNone(res['actual_tokens'])
        self.assertIsNone(res['actual_cost_usd'])
        self.assertTrue(any(e.get('http_status') == 402 for e in res['errors']))

    def test_mode_4_fault_recovery_wal(self) -> None:
        res = run_12act_real_paper_demo(
            mode='fault_recovery_wal',
            paper_id='qasper_2021',
            run_efficiency_audit=False,
        )
        self.assertTrue(res['all_acts_passed'])
        self.assertEqual(res['passed_acts'], 12)
        self.assertEqual(res['status'], 'completed')
        act5 = next(a for a in res['acts'] if a['act'] == 5)
        self.assertTrue(act5['metrics']['resumed_from_wal'])
        self.assertGreaterEqual(len(act5['metrics']['reused_completed_steps']), 1)
        self.assertGreaterEqual(act5['metrics']['retry_count'], 1)
        self.assertEqual(act5['metrics']['wal_pause_snapshot']['paused_status'], 'paused')

    def test_invalid_demo_mode_raises(self) -> None:
        with self.assertRaises(ValueError):
            run_12act_real_paper_demo(mode='unsupported_mode_xyz')

    def test_generated_receipt_artifact_integrity(self) -> None:
        receipt_path = WORKTREE_ROOT / 'release' / 'V8-Round3' / 'validation' / 'v8-round3-12act-demo-receipt.json'
        if not receipt_path.is_file():
            self.skipTest('Receipt file not yet generated')
        receipt = json.loads(receipt_path.read_text(encoding='utf-8'))
        self.assertEqual(receipt['schema'], SCHEMA_DEMO_RECEIPT_V8)
        self.assertTrue(receipt['all_modes_passed'])
        self.assertEqual(receipt['passed_modes'], 4)
        self.assertEqual(receipt['total_modes'], 4)
        self.assertEqual(set(receipt['modes'].keys()), set(VALID_DEMO_MODES))
        self.assertTrue(receipt['demo_ledger_chain']['valid'])
        self.assertEqual(receipt['demo_ledger_chain']['checked'], 4)
        self.assertIsNone(receipt['actual_tokens'])
        self.assertIsNone(receipt['actual_cost_usd'])


if __name__ == '__main__':
    unittest.main()
