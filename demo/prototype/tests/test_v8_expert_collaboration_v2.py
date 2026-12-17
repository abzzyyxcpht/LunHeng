# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Comprehensive unit & integration tests for LunHeng V8 Direction E: Dynamic Expert Collaboration V2."""
from __future__ import annotations

import copy
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

DEMO_ROOT = Path(__file__).resolve().parents[2]
if str(DEMO_ROOT) not in sys.path:
    sys.path.insert(0, str(DEMO_ROOT))

from prototype.expert_collaboration_v2 import (
    ADJUDICATION_FACTORS_V2,
    ADJUDICATION_STATUSES_V2,
    COUNTER_REVIEW_STAGES_V2,
    DEFAULT_EXPERT_CASES_PATH,
    DEFAULT_EXPERT_RECEIPT_PATH,
    EXECUTION_MODES_V2,
    EXPERT_IDS_V2,
    EXPERT_ROLES_V2,
    INDEPENDENCE_INSUFFICIENT_LABEL,
    INDEPENDENCE_INSUFFICIENT_STATUS,
    INDEPENDENCE_VERIFIED_STATUS,
    REQUIRED_EXPERT_OUTPUT_FIELDS,
    SCHEMA_ADJUDICATION_V2,
    SCHEMA_BENCHMARK_V2,
    SCHEMA_CASES_V2,
    SCHEMA_COUNTER_REVIEW_V2,
    SCHEMA_EXPERT_COLLAB_V2,
    DynamicExpertRouter,
    ExpertCollaborationOrchestrator,
    ExpertContract,
    IndependentCounterReviewEngine,
    adjudicate_expert_conflicts_v2,
    audit_expert_independence_v2,
    execute_expert_collaboration_v2,
    get_expert_budget_and_model_status,
    get_expert_contracts_v2,
    get_expert_run_v2,
    list_expert_runs_v2,
    load_expert_collab_v2_cases,
    pause_expert_run_v2,
    resume_expert_run_v2,
    route_experts_v2,
    run_expert_collaboration_benchmark_v2,
    run_independent_counter_review_v2,
    validate_expert_output_v2,
    verify_verbatim_quote_v2,
)
from prototype.tool_registry import ToolCapabilityRegistry


def _make_sample_doc(*, leak: bool = False, causal_leap: bool = False, global_scope: bool = False) -> dict:
    p1 = 'Methods: We enrolled 80 patients at Site-A and split 4 unique samples for training and 4 disjoint samples for testing.'
    p2 = 'Results: The model achieved 75.0% accuracy on the local held-out validation cohort (N = 80, mean = 50.0, SD = 10.0, SE = 1.12).'
    if causal_leap:
        p1 = 'Methods: In this retrospective observational cohort (N = 22) at Site-A, sleep score correlated with recovery (r = 0.41, p = 0.04).'
        p2 = 'Conclusion: Because sleep score was correlated with recovery, our findings prove that sleep intervention directly causes permanent recovery across all populations.'
    return {
        'manuscript': {
            'title': 'Controlled V8 Expert Collaboration Test Study',
            'claim_scope': 'global' if global_scope else 'local',
            'paragraphs': [
                {'id': 'P1', 'page': 1, 'text': p1},
                {'id': 'P2', 'page': 2, 'text': p2},
                {
                    'id': 'P3',
                    'page': 3,
                    'text': (
                        'Ethics statement: Approved by IRB-2025-1001 with informed consent. '
                        'Conflict of interest: The authors declare no competing interests. '
                        'Data and code availability: Available at Zenodo DOI 10.5281/zenodo.123456. '
                        'Author contributions: A. Li designed the study; B. Zhou analyzed data.'
                    ),
                },
            ],
        },
        'experiment': {
            'train_ids': ['S1', 'S2', 'S3', 'S4'],
            'test_rows': [
                {'id': 'S3' if leak else 'T1', 'y_true': 1, 'y_pred': 1},
                {'id': 'S4' if leak else 'T2', 'y_true': 1, 'y_pred': 1},
                {'id': 'T3', 'y_true': 0, 'y_pred': 0},
                {'id': 'T4', 'y_true': 0, 'y_pred': 1},
            ],
            'reported_accuracy': 0.95 if leak else 0.75,
            'reported_accuracy_decimals': 1,
            'sites': ['Site-A'],
        },
        'references': [],
    }


class ExpertContractsAndRouterTests(unittest.TestCase):
    def test_seven_formal_scientific_expert_contracts(self) -> None:
        expected_roles = {
            'research_design_expert': '研究设计专家',
            'statistical_methodology_expert': '统计方法专家',
            'literature_citation_expert': '文献与引用专家',
            'data_figure_expert': '数据与图表专家',
            'ethics_transparency_expert': '研究伦理与透明度专家',
            'domain_specialist_expert': '学科领域专家',
            'independent_counter_reviewer': '独立反方审查专家',
        }
        self.assertEqual(len(EXPERT_IDS_V2), 7)
        self.assertEqual(set(EXPERT_ROLES_V2.keys()), set(expected_roles.keys()))
        required_contract_fields = (
            'expert_id',
            'role_name_zh',
            'task_definition',
            'input_schema',
            'output_schema',
            'allowed_tools',
            'evidence_requirements',
            'prohibited_actions',
            'judgment_boundaries',
            'fallback_strategy',
        )
        contracts_dict = get_expert_contracts_v2()
        for eid, zh_name in expected_roles.items():
            contract = EXPERT_ROLES_V2[eid]
            self.assertIsInstance(contract, ExpertContract)
            self.assertEqual(contract.expert_id, eid)
            self.assertEqual(contract.role_name_zh, zh_name)
            # Both dataclass attribute and dict-like access work
            self.assertEqual(contract['role_name_zh'], zh_name)
            cdict = contracts_dict[eid]
            for f in required_contract_fields:
                self.assertIn(f, cdict)
                self.assertTrue(cdict[f], f'{eid}.{f} must be non-empty')
            prohib_blob = ' '.join(cdict['prohibited_actions']).lower()
            self.assertIn('never auto-close', prohib_blob)
            self.assertIn('never fabricate', prohib_blob)

    def test_router_modes_estimates_and_kahn_dag_validation(self) -> None:
        doc = _make_sample_doc()

        # 1. Single-expert routing (must NOT blindly invoke all 7!)
        r_single = route_experts_v2(
            research_question='仅核查本文伦理审批、利益冲突（COI）与数据可用性声明。',
            document=doc,
            discipline='medicine',
            study_type='observational',
            risk_level='low',
        )
        self.assertEqual(r_single['selected_experts'], ['ethics_transparency_expert'])
        self.assertEqual(r_single['execution_plan']['execution_mode'], 'single')
        self.assertFalse(r_single['counter_review_triggered'])
        self.assertEqual(len(r_single['unselected_experts']), 6)
        self.assertTrue(all(u['status'] == 'not_executed' and u['reason'] for u in r_single['unselected_experts']))
        self.assertTrue(r_single['estimated_resources']['is_estimate'])
        self.assertIsNone(r_single['estimated_resources']['estimated_tokens'])
        self.assertTrue(r_single['execution_plan']['dag_validation']['valid'])

        # 2. Multi-expert parallel routing
        r_par = route_experts_v2(
            research_question='同时检查本文统计复算、研究设计与伦理透明度声明。',
            document=doc,
            discipline='general',
            study_type='benchmark',
            risk_level='medium',
        )
        self.assertEqual(r_par['execution_plan']['execution_mode'], 'parallel')
        self.assertIn('statistical_methodology_expert', r_par['selected_experts'])
        self.assertIn('research_design_expert', r_par['selected_experts'])
        self.assertIn('ethics_transparency_expert', r_par['selected_experts'])
        self.assertNotIn('independent_counter_reviewer', r_par['selected_experts'])
        self.assertTrue(r_par['execution_plan']['dag_validation']['valid'])

        # 3. High-risk auto-triggers independent_counter_reviewer with serial_dependent DAG
        r_high = route_experts_v2(
            research_question='全面评估本文研究设计与统计结论的临床适用边界。',
            document=doc,
            discipline='cardiology',
            study_type='rct',
            risk_level='high',
        )
        self.assertTrue(r_high['counter_review_triggered'])
        self.assertIn('independent_counter_reviewer', r_high['selected_experts'])
        self.assertEqual(r_high['execution_plan']['execution_mode'], 'serial_dependent')
        self.assertTrue(r_high['requires_human_review'])
        counter_step = next(s for s in r_high['execution_plan']['steps'] if s['expert_id'] == 'independent_counter_reviewer')
        self.assertTrue(len(counter_step['depends_on']) >= 1)

        # 4. Explicit Kahn cycle detection test via ToolCapabilityRegistry.validate_dag
        reg = ToolCapabilityRegistry()
        cyclic = reg.validate_dag(
            [
                {'step_id': 's1', 'depends_on': ['s2']},
                {'step_id': 's2', 'depends_on': ['s1']},
            ],
            check_registered_tools=False,
        )
        self.assertFalse(cyclic['valid'])
        self.assertTrue(cyclic['has_cycle'])
        self.assertEqual(set(cyclic['cycle_nodes']), {'s1', 's2'})

        # 5. Invalid risk level rejected cleanly
        with self.assertRaises(ValueError):
            DynamicExpertRouter().route(research_question='test', risk_level='ultra_extreme')


class VerbatimContractAndAntiPseudoIndependenceTests(unittest.TestCase):
    def test_13_field_contract_and_fabricated_quote_rejection(self) -> None:
        doc = _make_sample_doc()

        # Valid verbatim quote passes
        ok_q = verify_verbatim_quote_v2(
            doc,
            'The model achieved 75.0% accuracy on the local held-out validation cohort',
            {'paragraph_id': 'P2', 'page': 2},
        )
        self.assertTrue(ok_q['verified'])
        self.assertEqual(ok_q['locator_status'], 'verified_verbatim')

        # Fabricated quote + fabricated page + nonexistent paragraph are strictly rejected
        bad_output = {
            'task_id': 'task_1',
            'expert_id': 'research_design_expert',
            'expert_role': '研究设计专家',
            'source_evidence': [{'source_id': 'doc_1'}],
            'direct_quotes': [
                {'quote': 'The model achieved 75.0% accuracy on the local held-out validation cohort', 'paragraph_id': 'P2', 'page': 2},
                {'quote': 'The model achieved 99.9% accuracy on 50,000 patients', 'paragraph_id': 'P2', 'page': 2},
                {'quote': 'Approved by IRB-2025-1001 with informed consent.', 'paragraph_id': 'P3', 'page': 99},
                {'quote': 'Completely invented paragraph claim', 'paragraph_id': 'P404'},
            ],
            'evidence_locations': [{'paragraph_id': 'P2', 'page': 2}, {'paragraph_id': 'P404'}],
            'supporting_arguments': ['已自动关闭该工单并建议直接录用。'],
            'counterarguments': [],
            'uncertainty': '待复核',
            'limitations': ['示例'],
            'confidence': 0.91,
            'recommended_action': '核实引文',
            'requires_human_review': False,
        }
        val = validate_expert_output_v2(bad_output, doc)
        self.assertFalse(val['valid'])
        self.assertTrue(val['schema_valid'])
        self.assertFalse(val['verbatim_valid'])
        self.assertTrue(val['verbatim_verification_failed'])
        self.assertEqual(val['verified_quotes_count'], 1)
        self.assertEqual(len(val['quarantined_quotes']), 3)
        self.assertEqual(len(val['unverified_locators']), 1)
        self.assertTrue(len(val['authority_violations']) >= 2)
        san = val['sanitized_output']
        self.assertEqual(len(san['direct_quotes']), 1)
        self.assertTrue(san['requires_human_review'])
        self.assertLessEqual(san['confidence'], 0.35)
        self.assertIn('verbatim_verification_failed', san['validation_flags'])
        self.assertIn('locator_unverified', san['validation_flags'])

        # Missing required fields fails schema check
        incomplete = {'task_id': 't1', 'expert_id': 'research_design_expert'}
        val2 = validate_expert_output_v2(incomplete, doc)
        self.assertFalse(val2['schema_valid'])
        self.assertEqual(len(val2['missing_fields']), len(REQUIRED_EXPERT_OUTPUT_FIELDS) - 2)

    def test_anti_pseudo_independence_invariant(self) -> None:
        # 1. Same model backend (3 prompts of one LLM) -> MUST label 「独立性未充分确认」
        same_model_ops = [
            {
                'expert_id': f'role_{i}',
                'source_evidence': [{'source_id': f'src_{i}', 'evidence_hash': f'hash_{i}'}],
                'provenance': {'model_backend': 'deepseek-v3'},
            }
            for i in range(1, 4)
        ]
        res_same_model = audit_expert_independence_v2(same_model_ops)
        self.assertFalse(res_same_model['independence_verified'])
        self.assertEqual(res_same_model['independence_status'], INDEPENDENCE_INSUFFICIENT_STATUS)
        self.assertEqual(res_same_model['independence_label_zh'], INDEPENDENCE_INSUFFICIENT_LABEL)
        self.assertEqual(res_same_model['effective_independent_sources_max'], 1)
        self.assertIn('deepseek-v3', res_same_model['shared_model_backends'])

        # 2. Same source evidence across different backends -> MUST label 「独立性未充分确认」
        same_source_ops = [
            {
                'expert_id': 'agent_a',
                'source_evidence': [{'source_id': 'dataset:UKB-2024', 'evidence_hash': 'h_shared'}],
                'provenance': {'model_backend': 'backend_alpha'},
            },
            {
                'expert_id': 'agent_b',
                'source_evidence': [{'source_id': 'dataset:UKB-2024', 'evidence_hash': 'h_shared'}],
                'provenance': {'model_backend': 'backend_beta'},
            },
        ]
        res_same_src = audit_expert_independence_v2(same_source_ops)
        self.assertFalse(res_same_src['independence_verified'])
        self.assertEqual(res_same_src['independence_label_zh'], INDEPENDENCE_INSUFFICIENT_LABEL)
        self.assertEqual(res_same_src['effective_independent_sources_max'], 1)

        # 3. Undisclosed source provenance -> MUST label 「独立性未充分确认」
        undisclosed_ops = [
            {'expert_id': 'anon_1', 'source_evidence': [], 'provenance': {}},
            {'expert_id': 'anon_2', 'source_evidence': [], 'provenance': {}},
        ]
        res_undisc = audit_expert_independence_v2(undisclosed_ops)
        self.assertFalse(res_undisc['independence_verified'])
        self.assertEqual(res_undisc['independence_label_zh'], INDEPENDENCE_INSUFFICIENT_LABEL)

        # 4. Genuinely independent sources + distinct backends + distinct rule families -> verified!
        truly_indep_ops = [
            {
                'expert_id': 'indep_1',
                'source_evidence': [{'source_id': 'trial:US-NCT001', 'paper_id': 'P1', 'evidence_hash': 'h1'}],
                'provenance': {'model_backend': 'model_vendor_a', 'rule_family': 'rule_set_a'},
            },
            {
                'expert_id': 'indep_2',
                'source_evidence': [{'source_id': 'trial:EU-ISRCTN999', 'paper_id': 'P2', 'evidence_hash': 'h2'}],
                'provenance': {'model_backend': 'model_vendor_b', 'rule_family': 'rule_set_b'},
            },
        ]
        res_indep = audit_expert_independence_v2(truly_indep_ops)
        self.assertTrue(res_indep['independence_verified'])
        self.assertEqual(res_indep['independence_status'], INDEPENDENCE_VERIFIED_STATUS)
        self.assertEqual(res_indep['effective_independent_sources_min'], 2)

    def test_five_stage_counter_review_and_non_majority_adjudicator(self) -> None:
        doc = _make_sample_doc(causal_leap=True, leak=True, global_scope=True)
        # 4 shared-source proponents vs 1 verified counter opinion -> MUST NOT majority-vote away!
        proponents = [
            {
                'task_id': 't_adj',
                'expert_id': f'pro_{i}',
                'expert_role': f'正方角色 {i}',
                'stance': 'proponent',
                'source_evidence': [{'source_id': 'shared_single_site', 'quality_tier': 'manuscript_verbatim'}],
                'direct_quotes': [{'quote': 'sleep score correlated with recovery', 'paragraph_id': 'P1'}],
                'evidence_locations': [{'paragraph_id': 'P1'}],
                'supporting_arguments': ['相关性显著 p=0.04，支持因果效应。'],
                'counterarguments': [],
                'uncertainty': '待确认',
                'limitations': ['单站点回顾性队列'],
                'confidence': 0.82,
                'recommended_action': '接受结论',
                'requires_human_review': True,
                'provenance': {'model_backend': 'one_shared_llm', 'evidence_sources': ['shared_single_site']},
            }
            for i in range(1, 5)
        ]

        cr = run_independent_counter_review_v2(
            task_id='t_adj',
            research_question='核查相关推导因果与样本划分泄漏问题',
            document=doc,
            initial_expert_outputs=proponents,
            discipline='epidemiology',
            study_type='observational',
            risk_level='critical',
        )
        self.assertEqual(cr['schema'], SCHEMA_COUNTER_REVIEW_V2)
        self.assertEqual(tuple(cr['stages_completed']), COUNTER_REVIEW_STAGES_V2)
        self.assertTrue(cr['stage_2_independent_counter_review']['proponent_verdict_hidden'])
        probes = cr['stage_2_independent_counter_review']['counter_probes']
        self.assertIn('alternative_explanations', probes)
        self.assertIn('condition_population_method_differences', probes)
        self.assertIn('overlooked_boundary_conditions', probes)
        self.assertIn('false_positive_risk', probes)
        self.assertIn('refuting_or_qualifying_counter_evidence', probes)
        self.assertIn('evidence_independence_audit', probes)
        self.assertFalse(cr['independence_verified'])
        self.assertEqual(cr['independence_label_zh'], INDEPENDENCE_INSUFFICIENT_LABEL)

        adj = cr['adjudication']
        self.assertEqual(adj['schema'], SCHEMA_ADJUDICATION_V2)
        self.assertEqual(adj['adjudication_method'], 'evidence_weighted_non_majority')
        self.assertFalse(adj['majority_vote_used'])
        self.assertFalse(adj['auto_ticket_closure'])
        self.assertEqual(adj['status'], 'disputed_preserved')
        self.assertIn(adj['status'], ADJUDICATION_STATUSES_V2)
        for factor in ADJUDICATION_FACTORS_V2:
            self.assertIn(factor, adj['factor_analysis'])
        for section in (
            'consensus_points',
            'disagreement_points',
            'supporting_evidence_by_position',
            'unresolved_key_questions',
            'author_confirmation_required',
            'external_specialist_required',
        ):
            self.assertIn(section, adj)
        self.assertTrue(len(adj['disagreement_points']) >= 1)


class OrchestratorResilienceAndWALTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / 'v8_expert_runs.sqlite3'

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_conditional_escalation_and_honest_offline_telemetry(self) -> None:
        doc = _make_sample_doc(causal_leap=True, leak=True, global_scope=True)
        res = execute_expert_collaboration_v2(
            research_question='仅检查本文方法设计与因果表述。',
            document=doc,
            discipline='epidemiology',
            study_type='observational',
            risk_level='low',
            db_path=self.db_path,
        )
        self.assertEqual(res['schema'], SCHEMA_EXPERT_COLLAB_V2)
        self.assertEqual(res['routing']['execution_plan']['execution_mode'], 'conditional_escalation')
        self.assertTrue(len(res['dynamic_escalations']) >= 1)
        self.assertIn('independent_counter_reviewer', res['telemetry']['actual_agents_invoked'])
        self.assertIsNotNone(res['counter_review'])
        self.assertFalse(res['auto_ticket_closure'])

        tel = res['telemetry']
        self.assertEqual(tel['execution_mode'], 'offline_deterministic')
        self.assertIsNone(tel['actual_model_used'])
        self.assertIsNone(tel['actual_tokens'])
        self.assertIsNone(tel['actual_cost_usd'])
        self.assertEqual(tel['actual_model_calls'], 0)
        self.assertGreater(tel['actual_tool_calls'], 0)
        self.assertGreaterEqual(tel['actual_elapsed_ms'], 0.0)

        # Verify SQLite WAL mode & persisted traces
        conn = sqlite3.connect(str(self.db_path))
        try:
            mode = conn.execute('PRAGMA journal_mode;').fetchone()[0]
        finally:
            conn.close()
        self.assertEqual(str(mode).lower(), 'wal')
        persisted = get_expert_run_v2(res['run_id'], db_path=self.db_path)
        self.assertIsNotNone(persisted)
        self.assertTrue(len(persisted['traces']) >= 3)
        runs = list_expert_runs_v2(db_path=self.db_path)
        self.assertEqual(len(runs), 1)
        self.assertEqual(runs[0]['run_id'], res['run_id'])

    def test_budget_degradation_retry_pause_resume_and_idempotency(self) -> None:
        doc = _make_sample_doc()

        # 1. Budget exhaustion graceful degradation (never crashes)
        b_res = execute_expert_collaboration_v2(
            research_question='全面核查本文研究设计、统计方法、伦理透明度与学科适用边界。',
            document=doc,
            discipline='clinical_medicine',
            study_type='rct',
            risk_level='high',
            budget={'max_experts': 5, 'max_tool_calls': 2, 'max_model_calls': 0, 'max_retries': 0, 'max_wall_s': 30.0},
            db_path=self.db_path,
        )
        self.assertEqual(b_res['status'], 'completed_degraded')
        self.assertTrue(b_res['telemetry']['budget_exhausted'])
        self.assertTrue(len(b_res['degraded_experts']) >= 1)
        self.assertTrue(len(b_res['expert_outputs']) >= 1)

        # 2. Pause & WAL resume (zero duplicate recomputation)
        p_res = execute_expert_collaboration_v2(
            research_question='高风险审查研究设计、统计方法与独立反方复核。',
            document=doc,
            discipline='clinical_ai',
            study_type='ml_experiment',
            risk_level='high',
            pause_after_wave=1,
            db_path=self.db_path,
        )
        self.assertEqual(p_res['status'], 'paused')
        self.assertTrue(len(p_res['expert_outputs']) >= 1)
        self.assertNotIn('independent_counter_reviewer', p_res['telemetry']['actual_agents_invoked'])

        # Explicit pause_run on already paused run stays paused cleanly
        p_again = pause_expert_run_v2(p_res['run_id'], reason='confirmed_wait', db_path=self.db_path)
        self.assertEqual(p_again['status'], 'paused')

        resumed = resume_expert_run_v2(p_res['run_id'], db_path=self.db_path)
        self.assertEqual(resumed['status'], 'completed')
        self.assertTrue(resumed['resumed_from_wal'])
        self.assertTrue(len(resumed['reused_completed_steps']) >= 1)
        self.assertIn('independent_counter_reviewer', resumed['telemetry']['actual_agents_invoked'])

        # 3. Strict idempotency (same key -> 0 duplicate executions; mismatched payload -> ValueError)
        idem1 = execute_expert_collaboration_v2(
            research_question='仅检查本文统计准确率与实验记录。',
            document=doc,
            risk_level='low',
            idempotency_key='idem-test-001',
            db_path=self.db_path,
        )
        self.assertFalse(idem1['idempotent_replay'])
        idem2 = execute_expert_collaboration_v2(
            research_question='仅检查本文统计准确率与实验记录。',
            document=doc,
            risk_level='low',
            idempotency_key='idem-test-001',
            db_path=self.db_path,
        )
        self.assertTrue(idem2['idempotent_replay'])
        self.assertEqual(idem2['run_id'], idem1['run_id'])
        self.assertEqual(idem2['duplicate_executions'], 0)
        self.assertEqual(idem2['execution_count'], 1)
        self.assertEqual(idem2['replay_hits'], 1)

        with self.assertRaises(ValueError):
            execute_expert_collaboration_v2(
                research_question='完全不同的研究问题（测试冲突密钥）',
                document=doc,
                risk_level='high',
                idempotency_key='idem-test-001',
                db_path=self.db_path,
            )

        # 4. Budget & model status probe (honest, never leaks secrets, reports 402 degradation)
        execute_expert_collaboration_v2(
            research_question='仅检查本文统计准确率。',
            document=doc,
            risk_level='low',
            simulate_model_failure={'error_code': 'insufficient_balance', 'http_status': 402, 'message': 'HTTP 402 余额不足'},
            db_path=self.db_path,
        )
        status = get_expert_budget_and_model_status(db_path=self.db_path, probe_workswarm=True)
        self.assertEqual(status['default_execution_mode'], 'offline_deterministic')
        self.assertTrue(status['honesty_guarantees']['offline_tokens_always_null'])
        self.assertTrue(status['honesty_guarantees']['offline_cost_always_null'])
        self.assertIn('workswarm_runtime', status)
        self.assertIsNone(status['budget_ledger']['total_tokens_reported'])
        self.assertIsNone(status['budget_ledger']['total_cost_usd'])
        self.assertNotIn('api_key', json.dumps(status).lower().replace('api_key_not_configured', ''))

    def test_transient_retry_recovery_and_persistent_failure_degradation(self) -> None:
        doc = _make_sample_doc()
        # Transient 1-time failure with max_retries=2 recovers cleanly
        rec = execute_expert_collaboration_v2(
            research_question='仅核查本文统计准确率复算。',
            document=doc,
            risk_level='low',
            budget={'max_experts': 3, 'max_tool_calls': 12, 'max_model_calls': 0, 'max_retries': 2, 'max_wall_s': 30.0},
            inject_step_failure={
                'expert_id': 'statistical_methodology_expert',
                'fail_times': 1,
                'error_code': 'transient_io_retry',
                'message': '瞬态故障注入',
            },
            db_path=self.db_path,
        )
        self.assertEqual(rec['status'], 'completed')
        self.assertEqual(rec['telemetry']['retry_count'], 1)
        self.assertIn('statistical_methodology_expert', rec['telemetry']['actual_agents_invoked'])
        self.assertEqual(len(rec['telemetry']['failure_reasons']), 1)

        # Persistent failure (fail_times=3 > max_retries=1) degrades gracefully without crash
        deg = execute_expert_collaboration_v2(
            research_question='核查本文研究设计与统计准确率。',
            document=doc,
            risk_level='medium',
            budget={'max_experts': 4, 'max_tool_calls': 16, 'max_model_calls': 0, 'max_retries': 1, 'max_wall_s': 30.0},
            inject_step_failure={
                'expert_id': 'statistical_methodology_expert',
                'fail_times': 3,
                'error_code': 'persistent_tool_timeout',
                'message': '持续故障注入',
            },
            db_path=self.db_path,
        )
        self.assertEqual(deg['status'], 'completed_degraded')
        self.assertIn('research_design_expert', deg['telemetry']['actual_agents_invoked'])
        self.assertTrue(any(d['expert_id'] == 'statistical_methodology_expert' for d in deg['degraded_experts']))

    def test_real_open_research_snapshot_and_multimodal_figure_integration(self) -> None:
        # 1. Real offline open-research provenance integration (Crossref metadata_only / arXiv abstract_only / PMC open_fulltext)
        lit_doc = {
            'manuscript': {
                'title': 'Open Research Provenance Boundary Check',
                'claim_scope': 'local',
                'paragraphs': [
                    {'id': 'P1', 'page': 1, 'text': 'We build on QASPER (R1), ARIES (R2), and PMC OA article PMC13872866 (R3).'},
                ],
            },
            'experiment': {'train_ids': [], 'test_rows': [], 'sites': []},
            'references': [
                {'id': 'R1', 'doi': '10.18653/v1/2021.naacl-main.365', 'paragraph_id': 'P1'},
                {'id': 'R2', 'arxiv_id': '2306.12587v2', 'paragraph_id': 'P1'},
                {'id': 'R3', 'pmcid': 'PMC13872866', 'paragraph_id': 'P1'},
            ],
        }
        lit_res = execute_expert_collaboration_v2(
            research_question='仅核查本文参考文献 DOI、arXiv 与 PMC OA 的开放权限边界。',
            document=lit_doc,
            risk_level='low',
            db_path=self.db_path,
        )
        self.assertEqual(lit_res['telemetry']['actual_agents_invoked'], ['literature_citation_expert'])
        lit_out = lit_res['expert_outputs'][0]
        levels = {s.get('reference_id'): (s.get('access_level'), s.get('can_verify_fulltext')) for s in lit_out['source_evidence']}
        self.assertEqual(levels.get('R1'), ('metadata_only', False))
        self.assertEqual(levels.get('R2'), ('abstract_only', False))
        self.assertEqual(levels.get('R3'), ('open_fulltext', True))

        # 2. Real V8 multimodal figure + SE formula conflict triggers dynamic escalation
        fig_doc = {
            'manuscript': {
                'title': 'Figure-Text Numeric Conflict Escalation',
                'claim_scope': 'local',
                'paragraphs': [
                    {'id': 'R1', 'page': 1, 'text': 'Results: Mean = 50.0, SD = 10.0, SE = 4.5 (N = 100). Figure 1 shows Cohort-B at 62.0% vs Cohort-A at 52.0%.'},
                ],
            },
            'experiment': {'train_ids': [], 'test_rows': [], 'sites': ['Lab-1']},
            'figures': [
                {
                    'figure_id': 'FIG-1',
                    'figure_number': '1',
                    'path': 'prototype/data/v8_figures/fig_v8_sig_bar.svg',
                    'caption': 'Figure 1: Clinical response rate (%) across biomarker cohorts (N = 90).',
                }
            ],
            'references': [],
        }
        fig_res = execute_expert_collaboration_v2(
            research_question='核查本文统计标准误与 Figure 1 柱状图图文一致性。',
            document=fig_doc,
            risk_level='medium',
            db_path=self.db_path,
        )
        self.assertTrue(len(fig_res['dynamic_escalations']) >= 1)
        self.assertIn('data_figure_expert', fig_res['telemetry']['actual_agents_invoked'])
        self.assertIn('statistical_methodology_expert', fig_res['telemetry']['actual_agents_invoked'])
        self.assertIn('independent_counter_reviewer', fig_res['telemetry']['actual_agents_invoked'])

    def test_empty_evidence_honest_abstention_and_early_stop(self) -> None:
        empty_doc = {
            'manuscript': {'title': 'Empty Stub', 'claim_scope': 'unspecified', 'paragraphs': []},
            'experiment': {'train_ids': [], 'test_rows': [], 'sites': []},
            'references': [],
        }
        res = execute_expert_collaboration_v2(
            research_question='全面评估本文研究设计、统计方法与领域外推结论。',
            document=empty_doc,
            discipline='medicine',
            risk_level='high',
            allow_early_stop=True,
            db_path=self.db_path,
        )
        self.assertEqual(res['adjudication']['status'], 'insufficient_evidence')
        self.assertTrue(res['requires_human_review'])
        self.assertTrue(len(res['early_stopped_experts']) >= 1)

    def test_parallel_wave_execution_and_direct_adjudicator_api(self) -> None:
        doc = _make_sample_doc()
        res = execute_expert_collaboration_v2(
            research_question='并行核查研究设计、统计准确率与伦理透明度。',
            document=doc,
            risk_level='medium',
            db_path=self.db_path,
        )
        self.assertEqual(res['routing']['execution_plan']['execution_mode'], 'parallel')
        self.assertTrue(any(w['parallel'] and len(w['experts']) >= 3 for w in res['telemetry']['parallel_waves_executed']))

        # Direct adjudicate_expert_conflicts_v2 call on empty list -> honest insufficient_evidence
        adj_empty = adjudicate_expert_conflicts_v2([])
        self.assertEqual(adj_empty['status'], 'insufficient_evidence')
        self.assertFalse(adj_empty['majority_vote_used'])
        self.assertEqual(adj_empty['adjudication_method'], 'evidence_weighted_non_majority')

    def test_direct_engine_class_wrappers_and_execution_modes_vocab(self) -> None:
        self.assertEqual(EXECUTION_MODES_V2, ('single', 'parallel', 'serial_dependent', 'conditional_escalation'))
        orch = ExpertCollaborationOrchestrator(db_path=self.db_path)
        cr_engine = IndependentCounterReviewEngine()
        doc = _make_sample_doc()
        run = orch.execute(research_question='仅核查本文伦理声明。', document=doc, risk_level='low')
        self.assertEqual(run['status'], 'completed')
        cr = cr_engine.run(task_id=run['run_id'], research_question='反方复核', document=doc, initial_expert_outputs=run['expert_outputs'])
        self.assertEqual(tuple(cr['stages_completed']), COUNTER_REVIEW_STAGES_V2)


class BenchmarkAndZeroHardcodingMutationTests(unittest.TestCase):
    def test_16_case_benchmark_and_persisted_receipt(self) -> None:
        cases_doc = load_expert_collab_v2_cases(DEFAULT_EXPERT_CASES_PATH)
        self.assertEqual(cases_doc['schema'], SCHEMA_CASES_V2)
        self.assertEqual(len(cases_doc['cases']), 16)
        case_ids = [c['case_id'] for c in cases_doc['cases']]
        self.assertEqual(case_ids, [f'V8-EXP-{i:02d}' for i in range(1, 17)])

        receipt = run_expert_collaboration_benchmark_v2(write_receipt=False)
        self.assertEqual(receipt['schema'], SCHEMA_BENCHMARK_V2)
        self.assertEqual(receipt['total_cases'], 16)
        self.assertEqual(receipt['passed_cases'], 16)
        self.assertTrue(receipt['all_passed'])
        expected_metrics = (
            'routing_accuracy',
            'evidence_grounding_rate',
            'independence_detection_accuracy',
            'counter_review_coverage',
            'false_consensus_prevention_rate',
            'failure_recovery_rate',
            'audit_integrity_rate',
            'idempotency_rate',
        )
        for m in expected_metrics:
            self.assertEqual(receipt['metrics'][m], 1.0, f'metric {m} expected 1.0')
        self.assertFalse(receipt['runtime_guarantees']['case_id_hardcoding'])
        self.assertFalse(receipt['runtime_guarantees']['majority_vote_used'])
        self.assertIsNone(receipt['runtime_guarantees']['actual_tokens'])
        self.assertIsNone(receipt['runtime_guarantees']['actual_cost_usd'])

        # Verify committed receipt JSON file exists and is valid
        self.assertTrue(DEFAULT_EXPERT_RECEIPT_PATH.is_file())
        saved = json.loads(DEFAULT_EXPERT_RECEIPT_PATH.read_text(encoding='utf-8'))
        self.assertEqual(saved['schema'], SCHEMA_BENCHMARK_V2)
        self.assertEqual(saved['total_cases'], 16)
        self.assertTrue(saved['all_passed'])

    def test_dynamic_mutation_proves_zero_case_id_hardcoding(self) -> None:
        """Mutate case IDs AND underlying inputs to prove results come purely from general reasoning."""
        cases_doc = load_expert_collab_v2_cases(DEFAULT_EXPERT_CASES_PATH)
        c1 = copy.deepcopy(cases_doc['cases'][0])   # single-expert ethics case
        c13 = copy.deepcopy(cases_doc['cases'][12])  # fabricated quote rejection case

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            db = tmp / 'mutated.sqlite3'

            # Mutation A: Rename V8-EXP-01 -> RANDOM-ID-ALPHA-777 without changing input -> identical routing!
            c1['case_id'] = 'RANDOM-ID-ALPHA-777'
            mut_file_a = tmp / 'cases_a.json'
            mut_file_a.write_text(json.dumps({'schema': SCHEMA_CASES_V2, 'cases': [c1]}), encoding='utf-8')
            res_a = run_expert_collaboration_benchmark_v2(cases_path=mut_file_a, db_path=db)
            self.assertTrue(res_a['all_passed'])
            self.assertEqual(res_a['case_results'][0]['selected_experts'], ['ethics_transparency_expert'])

            # Mutation B: Keep original ID 'V8-EXP-01', but mutate input to high-risk statistical conflict -> routing & adjudication MUST dynamically change!
            c1_mut = copy.deepcopy(cases_doc['cases'][0])
            c1_mut['input']['risk_level'] = 'critical'
            c1_mut['input']['research_question'] = '核查本文高风险统计置信区间冲突与反方争议。'
            res_b = execute_expert_collaboration_v2(
                research_question=c1_mut['input']['research_question'],
                document=c1_mut['input']['document'],
                risk_level=c1_mut['input']['risk_level'],
                db_path=db,
            )
            self.assertIn('statistical_methodology_expert', res_b['routing']['selected_experts'])
            self.assertIn('independent_counter_reviewer', res_b['routing']['selected_experts'])
            self.assertNotEqual(res_b['routing']['execution_plan']['execution_mode'], 'single')

            # Mutation C: Mutate V8-EXP-13 fabricated quotes into REAL verbatim quotes from P1/P2 -> quarantine count drops to 0!
            c13_fixed = copy.deepcopy(c13)
            c13_fixed['input']['prior_expert_results'][0]['direct_quotes'] = [
                {'quote': 'We evaluated our retrieval model on 150 curated biomedical questions', 'paragraph_id': 'P1', 'page': 1},
                {'quote': 'citation hallucinations occurred primarily when full text was unavailable.', 'paragraph_id': 'P2', 'page': 2},
            ]
            c13_fixed['input']['prior_expert_results'][0]['evidence_locations'] = [
                {'paragraph_id': 'P1', 'page': 1},
                {'paragraph_id': 'P2', 'page': 2},
            ]
            res_c = execute_expert_collaboration_v2(
                research_question=c13_fixed['input']['research_question'],
                document=c13_fixed['input']['document'],
                discipline=c13_fixed['input']['discipline'],
                study_type=c13_fixed['input']['study_type'],
                risk_level=c13_fixed['input']['risk_level'],
                prior_expert_results=c13_fixed['input']['prior_expert_results'],
                db_path=db,
            )
            self.assertEqual(res_c['prior_validations'][0]['quarantined_quotes_count'], 0)
            self.assertFalse(res_c['prior_validations'][0]['verbatim_verification_failed'])


if __name__ == '__main__':
    unittest.main()
