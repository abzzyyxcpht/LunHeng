# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Comprehensive tests for V7 Agent Planner Tools, BENCH-10/12/13 Root-Cause Fixes,
Generalization on Unseen Manuscripts, and V7 Multi-Model Real Benchmark Engine."""
from __future__ import annotations

from contextlib import closing
import copy
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest import mock

from prototype.agent_orchestrator_v6 import (
    create_and_run_v6_task,
    resume_v6_task,
    start_v6_task,
)
from prototype.tool_registry import (
    SCHEMA as V6_REGISTRY_SCHEMA,
    SCHEMA_V7 as V7_REGISTRY_SCHEMA,
    V6_TOOL_NAMES,
    V7_TOOL_NAMES,
    export_manifest,
    export_v7_manifest,
    get_default_registry,
    select_tools_for_goal,
    validate_dag,
)
from prototype.v6_benchmark_suite import (
    FROZEN_CASES_PATH,
    V7_MODES,
    load_frozen_cases,
    run_v6_benchmark,
)
from prototype.v7_model_eval import (
    MODEL_EVAL_PROFILES,
    SCHEMA as MODEL_EVAL_SCHEMA,
    PrivacyConsentError,
    V7ModelEvalStore,
    compute_statistical_summary,
    estimate_cost_usd,
    evaluate_online_profile,
    invoke_online_profile_on_case,
    list_model_profiles,
    redact_document_for_external_llm,
    run_v7_multi_model_eval,
)
from prototype.v7_planner_tools import (
    INSUFFICIENT_EVIDENCE_LABEL,
    audit_claim_strength_and_evidence_gaps,
    audit_rebuttal_revision_consistency,
    run_cross_paper_verification,
    run_multimodal_figure_audit,
)

PROTOTYPE_DIR = Path(__file__).resolve().parents[1]


class V7ToolRegistryAndPlannerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        catalog = load_frozen_cases(FROZEN_CASES_PATH)
        cls.cases_by_id = {c['case_id']: c for c in catalog['cases']}

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.db_path = Path(self._tmp.name) / 'v7_agent_runs.sqlite3'

    def tearDown(self) -> None:
        self._tmp.cleanup()

    # -------------------------------------------------------------------------
    # 1. 16-Tool Registry Backward Compatibility + V7 Extensions
    # -------------------------------------------------------------------------
    def test_v7_registry_16_tools_and_v6_backward_compatibility(self) -> None:
        v6_manifest = export_manifest()
        self.assertEqual(v6_manifest['schema'], V6_REGISTRY_SCHEMA)
        self.assertEqual(v6_manifest['tool_count'], 12)
        self.assertEqual(v6_manifest['total_registered_tools'], 16)
        self.assertEqual(v6_manifest['v7_extensions_count'], 4)
        self.assertEqual({t['name'] for t in v6_manifest['tools']}, set(V6_TOOL_NAMES))

        v7_manifest = export_v7_manifest()
        self.assertEqual(v7_manifest['schema'], V7_REGISTRY_SCHEMA)
        self.assertEqual(v7_manifest['tool_count'], 16)
        self.assertEqual(len(v7_manifest['tools']), 16)
        self.assertEqual(
            {t['name'] for t in v7_manifest['tools']},
            set(V6_TOOL_NAMES) | set(V7_TOOL_NAMES),
        )

        # DAG validation accepts all 4 new V7 capabilities
        dag = validate_dag([
            {'step_id': 's1', 'tool_name': 'deterministic_audit', 'depends_on': []},
            {'step_id': 's2', 'tool_name': 'claim_strength_audit', 'depends_on': ['s1']},
            {'step_id': 's3', 'tool_name': 'rebuttal_verification', 'depends_on': ['s1']},
            {'step_id': 's4', 'tool_name': 'multimodal_figure_audit', 'depends_on': ['s1']},
            {'step_id': 's5', 'tool_name': 'cross_paper_verification', 'depends_on': ['s1']},
        ])
        self.assertTrue(dag['valid'])
        self.assertEqual(dag['unknown_tools'], [])

        # Lazy sibling bridges handle missing optional engines gracefully without crashing
        probe_doc = {'manuscript': {'title': 'T', 'paragraphs': [{'id': 'P1', 'text': 'Minimal prose.'}]}}
        mm = run_multimodal_figure_audit(probe_doc)
        cp = run_cross_paper_verification(probe_doc)
        self.assertIn(mm['status'], ('unavailable', 'completed'))
        self.assertIn(cp['status'], ('unavailable', 'completed'))

        # Goal routing selects new V7 capabilities purely via semantic task_types & context
        sel_mm = select_tools_for_goal('执行多模态图表核查与跨论文引用验证', {'document': probe_doc})
        mm_names = [s['tool_name'] for s in sel_mm]
        self.assertIn('multimodal_figure_audit', mm_names)
        self.assertIn('cross_paper_verification', mm_names)

        # Verify ZERO case-ID hardcoding in V7 planner modules
        for fname in ('v7_planner_tools.py', 'agent_orchestrator_v6.py', 'tool_registry.py'):
            src = (PROTOTYPE_DIR / fname).read_text(encoding='utf-8')
            for forbidden in ('BENCH-10', 'BENCH-12', 'BENCH-13', 'P_CLAIM', 'P_CONCL'):
                self.assertNotIn(forbidden, src, f'{fname} 不得硬编码基准标识符 {forbidden}')

    # -------------------------------------------------------------------------
    # 2. Root-Cause Fix Verification: BENCH-10, BENCH-12, BENCH-13 via Orchestrator
    # -------------------------------------------------------------------------
    def test_bench10_dynamic_replan_and_claim_strength_audit(self) -> None:
        case10 = self.cases_by_id['BENCH-10']
        doc = copy.deepcopy(case10['document'])

        # 1) Narrow goal (statistics + citations ONLY, NOT mentioning claims/consistency/full-check)
        #    proves dynamic mid-run replanning splices `claim_strength_audit` when deterministic_audit
        #    finds 0 confirmed issues on a manuscript containing unbacked quantitative causal prose!
        run = start_v6_task(
            doc,
            '统计复算与参考文献引文核查',
            project_id='test_b10_replan',
            db_path=self.db_path,
        )
        self.assertEqual(run['status'], 'completed')
        by_tool = {s['tool_name']: s for s in run['steps']}
        self.assertIn('claim_strength_audit', by_tool)
        cs_step = by_tool['claim_strength_audit']
        self.assertEqual(cs_step['status'], 'completed')
        self.assertTrue(cs_step['dynamically_added'])
        self.assertGreaterEqual(len(run['replan_history']), 1)
        self.assertIn('claim_strength_audit', run['replan_history'][-1]['added_tools'])
        self.assertEqual(cs_step['details']['status'], 'insufficient_evidence')
        self.assertEqual(cs_step['details']['verdict_label'], INSUFFICIENT_EVIDENCE_LABEL)
        locs = cs_step['details']['locators']
        self.assertIn('P_CLAIM', locs)
        self.assertIn('P_CONCL', locs)
        # Never misclassifies insufficient evidence as confirmed fraud
        self.assertTrue(all(i['status'] == 'insufficient_evidence' for i in cs_step['details']['issues']))

        # 2) Broad/comprehensive goal plans `claim_strength_audit` directly upfront
        broad_run = start_v6_task(
            doc,
            '全面核查论文结论与一致性',
            project_id='test_b10_broad',
            db_path=self.db_path,
        )
        self.assertEqual(broad_run['status'], 'completed')
        broad_by_tool = {s['tool_name']: s for s in broad_run['steps']}
        self.assertIn('claim_strength_audit', broad_by_tool)
        self.assertEqual(broad_by_tool['claim_strength_audit']['details']['status'], 'insufficient_evidence')

    def test_bench12_cross_version_invalidation_and_wal_resume_context_persistence(self) -> None:
        case12 = self.cases_by_id['BENCH-12']
        doc = copy.deepcopy(case12['document'])
        prev_doc = copy.deepcopy(case12['previous_document'])
        prior_anchors = copy.deepcopy(case12['prior_evidence_anchors'])

        # Pause after step 1, then resume WITHOUT re-passing previous_document/prior_anchors
        # to prove SQLite WAL persists revision context across pause/resume!
        paused = create_and_run_v6_task(
            doc,
            '基础核查',
            project_id='test_b12',
            pause_after_step=1,
            previous_document=prev_doc,
            prior_anchors=prior_anchors,
            db_path=self.db_path,
        )
        self.assertEqual(paused['status'], 'paused')
        self.assertEqual(paused['usage']['steps_completed'], 1)

        resumed = resume_v6_task(paused['run_id'], doc, db_path=self.db_path)
        self.assertEqual(resumed['status'], 'completed')
        self.assertGreaterEqual(resumed['usage']['skipped_already_completed_count'], 1)

        by_tool = {s['tool_name']: s for s in resumed['steps']}
        self.assertEqual(by_tool['deterministic_audit']['execution_count'], 1)
        self.assertIn('evidence_invalidation', by_tool)
        inv_details = by_tool['evidence_invalidation']['details']
        self.assertEqual(inv_details['mode'], 'delta_invalidation_check')
        self.assertTrue(inv_details['detected'])
        self.assertGreaterEqual(len(inv_details['invalidated_anchors']), 2)
        self.assertIn('P2', inv_details['locators'])
        self.assertIn('P3', inv_details['locators'])
        self.assertGreaterEqual(len(inv_details['changed_fact_ids']), 1)

    def test_bench13_rebuttal_verification_and_wal_resume(self) -> None:
        case13 = self.cases_by_id['BENCH-13']
        doc = copy.deepcopy(case13['document'])
        prev_doc = copy.deepcopy(case13['previous_document'])
        rebuttal = case13['rebuttal']

        paused = create_and_run_v6_task(
            doc,
            '核查修订稿一致性',
            project_id='test_b13',
            pause_after_step=1,
            previous_document=prev_doc,
            rebuttal_text=rebuttal,
            db_path=self.db_path,
        )
        self.assertEqual(paused['status'], 'paused')

        resumed = resume_v6_task(paused['run_id'], doc, db_path=self.db_path)
        self.assertEqual(resumed['status'], 'completed')

        by_tool = {s['tool_name']: s for s in resumed['steps']}
        self.assertIn('rebuttal_verification', by_tool)
        reb_details = by_tool['rebuttal_verification']['details']
        self.assertGreaterEqual(reb_details['mismatch_count'], 1)
        issue = reb_details['confirmed_issues'][0]
        self.assertEqual(issue['family'], 'rebuttal.revision_mismatch')
        self.assertEqual(issue['status'], 'confirmed')
        self.assertIn('T1', issue['locators'])
        self.assertIn('rebuttal', issue['locators'])

    # -------------------------------------------------------------------------
    # 3. Generalization Tests on Brand-New UNSEEN Manuscripts (Zero Hardcoding)
    # -------------------------------------------------------------------------
    def test_generalization_on_unseen_manuscripts(self) -> None:
        # Unseen Case A: Brand-new Chinese/English observational causal overclaim
        unseen_causal_doc = {
            'manuscript': {
                'title': '基于概念模型的术后康复路径探讨',
                'claim_scope': 'local',
                'paragraphs': [
                    {'id': 'S1', 'text': '摘要：本文提出一种概念框架用于术后护理调度。'},
                    {'id': 'S_DISC_9', 'text': '讨论：该路径因果地缩短住院恢复时间 6.5 天并提升患者生存率 22.0%。'},
                ],
            },
            'experiment': {'train_ids': [], 'test_rows': [], 'reported_accuracy': None, 'sites': []},
            'references': [],
        }
        cs_res = audit_claim_strength_and_evidence_gaps(unseen_causal_doc)
        self.assertEqual(cs_res['status'], 'insufficient_evidence')
        self.assertEqual(cs_res['locators'], ['S_DISC_9'])
        self.assertEqual(cs_res['issues'][0]['family'], 'unsupported_causal_claim')

        # Unseen Case B: Valid manuscript WITH empirical test_rows + p-value -> 0 false positives
        backed_doc = {
            'manuscript': {
                'title': 'Randomized Controlled Validation Study',
                'claim_scope': 'local',
                'paragraphs': [
                    {'id': 'A1', 'text': 'Method: In a randomized controlled trial (RCT), 4 samples were evaluated (p = 0.004, 95% CI [0.71, 0.94]).'},
                    {'id': 'A2', 'text': 'Results: Intervention causally reduces complication rate by 15.0% relative to control.'},
                ],
            },
            'experiment': {
                'train_ids': ['T1', 'T2'],
                'test_rows': [{'id': 'E1', 'y_true': 1, 'y_pred': 1}, {'id': 'E2', 'y_true': 0, 'y_pred': 0}],
                'reported_accuracy': 1.0,
                'sites': ['Center-1'],
            },
            'references': [],
        }
        cs_backed = audit_claim_strength_and_evidence_gaps(backed_doc)
        self.assertEqual(cs_backed['findings_count'], 0)

        # Unseen Case C: Multi-claim rebuttal mismatch (Table 2 row + sample size + p-values)
        unseen_rev_doc = {
            'manuscript': {
                'title': 'Unseen Genomics Revision',
                'claim_scope': 'local',
                'paragraphs': [
                    {'id': 'U1', 'text': 'Method: We evaluated 100 samples from a single sequencing batch.'},
                    {
                        'id': 'TAB_2',
                        'kind': 'table',
                        'text': 'Table 2 Benchmark F1 scores\nModel | F1 (%)\nBaseline | 74.0%\nOurs | 81.2%',
                        'table': {'number': '2', 'caption': 'Benchmark F1 scores'},
                    },
                    {'id': 'U3', 'text': 'Results: Ours attains 81.2% F1 score on the validation split.'},
                ],
            },
            'experiment': {'train_ids': [], 'test_rows': [], 'reported_accuracy': None, 'sites': []},
            'references': [],
        }
        mismatched_rebuttal = (
            'We thank the reviewer. Table 2 row Ours has been updated to 88.7%. '
            'We also revised sample size to N=420 and added p-values to the results section.'
        )
        reb_bad = audit_rebuttal_revision_consistency(unseen_rev_doc, rebuttal_text=mismatched_rebuttal)
        ids_bad = {i['id'] for i in reb_bad['confirmed_issues']}
        self.assertIn('rebuttal.revision_mismatch.table_2', ids_bad)
        self.assertIn('rebuttal.revision_mismatch.sample_size_420', ids_bad)
        self.assertIn('rebuttal.revision_mismatch.statistical_addition', ids_bad)
        self.assertIn('TAB_2', reb_bad['locators'])

        # Unseen Case D: Honest rebuttal matching revised Table 2 -> 0 false positives!
        honest_rebuttal = 'Table 2 row Ours was updated to 81.2% and sample size was revised to N=100.'
        reb_ok = audit_rebuttal_revision_consistency(unseen_rev_doc, rebuttal_text=honest_rebuttal)
        self.assertEqual(reb_ok['findings_count'], 0)
        self.assertGreaterEqual(len(reb_ok['verified_claims']), 2)

    # -------------------------------------------------------------------------
    # 4. Full 15-Case Frozen Benchmark: v7_agent_planner == 15/15 & WAL 100%
    # -------------------------------------------------------------------------
    def test_v7_agent_planner_achieves_15_of_15_and_100pct_wal_recovery(self) -> None:
        run = run_v6_benchmark(modes=['v7_agent_planner'], repeats=1, save=False)
        self.assertIn('v7_agent_planner', V7_MODES)
        m = run['mode_metrics']['v7_agent_planner']
        self.assertEqual(m['passed_cases'], 15)
        self.assertEqual(m['failed_cases'], 0)
        self.assertEqual(m['f1'], 1.0)
        self.assertEqual(m['precision'], 1.0)
        self.assertEqual(m['recall'], 1.0)
        self.assertEqual(m['false_positive_rate'], 0.0)
        self.assertEqual(m['hallucination_rate'], 0.0)
        self.assertEqual(m['human_agreement'], 1.0)
        self.assertEqual(m['task_completion_rate'], 1.0)
        self.assertEqual(m['recovery_success_rate'], 1.0)
        self.assertGreaterEqual(m['recovery_counts']['attempted'], 5)

        drill = {item['case_id']: item for item in run['case_drilldown']}
        for cid in ('BENCH-10', 'BENCH-12', 'BENCH-13'):
            self.assertTrue(
                drill[cid]['modes']['v7_agent_planner']['passed'],
                f'{cid} 应由真实 V7 编排器通过：{drill[cid]["modes"]["v7_agent_planner"]["reason"]}',
            )


class V7MultiModelEvalTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.db_path = Path(self._tmp.name) / 'v6_benchmarks.sqlite3'

    def tearDown(self) -> None:
        self._tmp.cleanup()

    # -------------------------------------------------------------------------
    # 5. Mandatory Privacy Consent Gate & PII Redaction
    # -------------------------------------------------------------------------
    def test_privacy_consent_gate_blocks_by_default_and_redacts_pii(self) -> None:
        sample_doc = {
            'manuscript': {
                'title': 'Evaluation at Stanford University Hospital',
                'claim_scope': 'local',
                'paragraphs': [
                    {
                        'id': 'P1',
                        'text': (
                            'Corresponding author: Dr. Jane Doe (jane.doe@stanford.edu, ORCID 0000-0002-1825-0097, '
                            'tel 650-555-1234). Work conducted at Peking University and 北京协和附属医院. '
                            'Test accuracy is 90.0%.'
                        ),
                    },
                ],
            },
            'experiment': {
                'train_ids': ['TR1'],
                'test_rows': [{'id': 'TE1', 'y_true': 1, 'y_pred': 1}],
                'reported_accuracy': 0.9,
                'sites': ['Stanford University Hospital'],
            },
            'references': [],
        }

        # Direct low-level invoke MUST raise PrivacyConsentError when allow_external_transmission=False
        with mock.patch('prototype.v7_model_eval.invoke_via_openjiuwen') as mocked_llm:
            with self.assertRaises(PrivacyConsentError):
                invoke_online_profile_on_case(
                    'minimax_flash_single_low',
                    {'case_id': 'SYN-1'},
                    sample_doc,
                    allow_external_transmission=False,
                )
            mocked_llm.assert_not_called()

        # High-level multi-model eval blocks online profiles without making any network/LLM calls
        with mock.patch('prototype.v7_model_eval.invoke_via_openjiuwen') as mocked_llm:
            blocked_res = run_v7_multi_model_eval(
                offline_modes=[],
                online_profiles=['minimax_flash_single_low', 'deepseek_chat'],
                case_ids=['BENCH-01'],
                repeats=1,
                allow_external_transmission=False,
                save=False,
            )
            mocked_llm.assert_not_called()
        self.assertFalse(blocked_res['ok'])
        self.assertEqual(blocked_res['schema'], MODEL_EVAL_SCHEMA)
        self.assertEqual(blocked_res['execution_mode'], 'offline_deterministic')
        self.assertEqual(
            blocked_res['online_results']['minimax_flash_single_low']['status'],
            'blocked_privacy_consent_required',
        )
        self.assertEqual(blocked_res['online_results']['minimax_flash_single_low']['model_call_count'], 0)

        # Redaction removes emails, ORCIDs, phones, author lines, institutions while keeping 90.0%
        redacted, counts = redact_document_for_external_llm(sample_doc)
        red_text = redacted['manuscript']['paragraphs'][0]['text']
        self.assertNotIn('jane.doe@stanford.edu', red_text)
        self.assertNotIn('0000-0002-1825-0097', red_text)
        self.assertNotIn('650-555-1234', red_text)
        self.assertNotIn('北京协和附属医院', red_text)
        self.assertIn('90.0%', red_text)
        self.assertEqual(redacted['experiment']['sites'], ['Site-1'])
        self.assertGreaterEqual(counts['emails'], 1)
        self.assertGreaterEqual(counts['institutions'], 1)

    # -------------------------------------------------------------------------
    # 6. Multi-Provider Honesty (Unconfigured Needs API Key, Zero Fabrication)
    # -------------------------------------------------------------------------
    def test_unconfigured_providers_report_honestly_without_fabrication(self) -> None:
        profiles = list_model_profiles()
        ids = {p['profile_id'] for p in profiles}
        self.assertEqual(ids, set(MODEL_EVAL_PROFILES.keys()))
        for expected in (
            'minimax_flash_single_low',
            'minimax_flash_single_medium',
            'minimax_flash_workswarm_multi',
            'deepseek_chat',
            'qwen_plus',
            'claude_sonnet',
            'modelarts_deepseek',
        ):
            self.assertIn(expected, ids)

        # Clear provider env vars and confirm unconfigured adapters honestly skip with 0 calls
        clean_env = {
            k: v for k, v in os.environ.items()
            if k not in ('DEEPSEEK_API_KEY', 'DASHSCOPE_API_KEY', 'ANTHROPIC_API_KEY', 'MODELARTS_API_KEY')
        }
        with mock.patch.dict(os.environ, clean_env, clear=True):
            with mock.patch('prototype.v7_model_eval.detailed_model_status', return_value={'configured': False, 'provider': 'MiniMax'}):
                res = evaluate_online_profile(
                    'deepseek_chat',
                    case_ids=['BENCH-01'],
                    repeats=2,
                    allow_external_transmission=True,
                )
        self.assertEqual(res['status'], 'unconfigured_needs_api_key')
        self.assertEqual(res['execution_mode'], 'unconfigured_needs_api_key')
        self.assertEqual(res['model_call_count'], 0)
        self.assertIsNone(res['estimated_cost_usd'])

    # -------------------------------------------------------------------------
    # 7. Statistical Rigor, Cost Cards, Multi-Agent Gain & SQLite WAL Receipts
    # -------------------------------------------------------------------------
    def test_statistical_rigor_live_online_comparison_and_wal_persistence(self) -> None:
        # Unit-check Student-t CI95 & percentiles
        stats = compute_statistical_summary([0.80, 0.85, 0.90], clamp_unit_interval=True)
        self.assertEqual(stats['n'], 3)
        self.assertAlmostEqual(stats['mean'], 0.85, places=4)
        self.assertGreater(stats['std'], 0.0)
        self.assertIsNotNone(stats['ci95'])
        self.assertLessEqual(stats['ci95'][0], stats['mean'])
        self.assertGreaterEqual(stats['ci95'][1], stats['mean'])

        # Rate card checks: known model returns estimate; preview model returns None
        est_ds, is_est_ds, _ = estimate_cost_usd('deepseek-chat', 10_000, 5_000)
        self.assertTrue(is_est_ds)
        self.assertIsNotNone(est_ds)
        self.assertGreater(est_ds, 0.0)
        est_mm, is_est_mm, _ = estimate_cost_usd('MiniMax-M3.1-Flash-Preview', 10_000, 5_000)
        self.assertTrue(is_est_mm)
        self.assertIsNone(est_mm)

        # Simulate a controlled 3-repeat live evaluation comparing single_agent vs workswarm_multi_agent
        # alongside offline deterministic baselines, verifying zero API key leakage in WAL receipts!
        fake_secret = 'sk-' + 'test-never-leak-this-secret-token-99999'

        def _fake_invoke(system: str, user: str, settings: dict, api_key: str, *, max_tokens: int | None = None):
            # Confirm api_key was passed internally but never echoed
            self.assertEqual(api_key, fake_secret)
            is_spec_a = 'Specialist Agent A' in system
            is_spec_b = 'Specialist Agent B' in system
            payload = json.loads(user)
            paras = payload['manuscript']['paragraphs']
            first_text = paras[1]['text'] if len(paras) > 1 else paras[0]['text']
            if is_spec_a:
                # Specialist A accurately finds BENCH-01 metric conflict with verbatim quote
                body = {
                    'confirmed_issues': [
                        {'id': 'ledger.metric_conflict.accuracy', 'family': 'ledger.metric_conflict', 'locators': ['P1', 'P4']},
                    ],
                    'insufficient_signals': [],
                    'locators': ['P1', 'P4'],
                    'citations': [{'paragraph_id': 'P1', 'quote': first_text[:40]}],
                }
            elif is_spec_b:
                body = {
                    'confirmed_issues': [],
                    'insufficient_signals': [],
                    'locators': ['P4'],
                    'citations': [],
                }
            else:
                # Single-agent misses P4 locator & emits an ungrounded quote (exposing WorkSwarm gain!)
                body = {
                    'confirmed_issues': [
                        {'id': 'ledger.metric_conflict.accuracy', 'family': 'ledger.metric_conflict', 'locators': ['P1']},
                    ],
                    'insufficient_signals': [],
                    'locators': ['P1'],
                    'citations': [{'paragraph_id': 'P1', 'quote': 'fabricated quote not in manuscript'}],
                }
            return {
                'text': json.dumps(body, ensure_ascii=False),
                'model': settings['model'],
                'usage': {'input_tokens': 500, 'output_tokens': 180},
                'elapsed_ms': 42.5,
                'stop_reason': 'end_turn',
                'request_id': 'req_mock_01',
                'sdk': 'openjiuwen.core.foundation.llm',
            }

        with mock.patch('prototype.v7_model_eval._profile_is_configured', return_value=(True, 'env:TEST_MASKED')), \
             mock.patch('prototype.v7_model_eval._resolve_profile_key_private', return_value=fake_secret), \
             mock.patch('prototype.v7_model_eval.invoke_via_openjiuwen', side_effect=_fake_invoke):
            eval_res = run_v7_multi_model_eval(
                offline_modes=['pure_rules_v5', 'v7_agent_planner'],
                online_profiles=['minimax_flash_single_medium', 'minimax_flash_workswarm_multi'],
                case_ids=['BENCH-01'],
                repeats=3,
                allow_external_transmission=True,
                redact_sensitive=True,
                save=True,
                db_path=self.db_path,
                label='V7 Single vs WorkSwarm Controlled Eval',
            )

        self.assertTrue(eval_res['ok'])
        self.assertEqual(eval_res['schema'], MODEL_EVAL_SCHEMA)
        self.assertEqual(eval_res['execution_mode'], 'live_online_llm')
        self.assertTrue(eval_res['saved'])
        self.assertEqual(eval_res['repeats'], 3)

        single = eval_res['online_results']['minimax_flash_single_medium']
        swarm = eval_res['online_results']['minimax_flash_workswarm_multi']
        self.assertEqual(single['execution_mode'], 'live_online_llm')
        self.assertEqual(swarm['execution_mode'], 'live_online_llm')
        self.assertEqual(single['total_prompt_tokens'], 1500)
        self.assertEqual(swarm['total_prompt_tokens'], 3000)
        self.assertIsNone(single['estimated_cost_usd'])  # Preview model -> honest null
        self.assertEqual(single['failed_requests'], 0)
        self.assertIsNotNone(single['metric_stats']['f1']['ci95'])
        self.assertGreater(swarm['f1'], single['f1'])
        self.assertEqual(swarm['hallucination_rate'], 0.0)
        self.assertGreater(single['hallucination_rate'], 0.0)

        # Capability profile verifies multi-agent gain and explicit statistical limitations notice
        cap = eval_res['model_capability_profile']
        self.assertEqual(cap['multi_agent_gain']['status'], 'measured')
        self.assertGreater(cap['multi_agent_gain']['delta_f1_workswarm_vs_single'], 0.0)
        self.assertIn('verbatim_grounding_accuracy', cap)
        self.assertIn('planning_accuracy', cap)
        self.assertIn('unsupported_inference_rate', cap)
        self.assertIn('cross_paper_reasoning', cap)
        self.assertIn('multimodal_readiness', cap)
        self.assertIn('cost_vs_quality_summary', cap)
        self.assertIn('N=1', cap['sample_size_and_limitations_notice'])

        # Security invariant: raw API key NEVER appears in serialized result or SQLite WAL DB!
        serialized = json.dumps(eval_res, ensure_ascii=False)
        self.assertNotIn(fake_secret, serialized)

        # Verify SQLite WAL additive table `v7_model_eval_runs` persistence & mode filtering
        store = V7ModelEvalStore(self.db_path)
        with closing(sqlite3.connect(self.db_path)) as conn:
            mode = conn.execute('PRAGMA journal_mode').fetchone()[0]
            raw_row = conn.execute(
                'SELECT payload_json FROM v7_model_eval_runs WHERE eval_id = ?',
                (eval_res['eval_id'],),
            ).fetchone()[0]
        self.assertEqual(str(mode).lower(), 'wal')
        self.assertNotIn(fake_secret, raw_row)

        listed_live = store.list_evals(execution_mode='live_online_llm')
        self.assertEqual(len(listed_live), 1)
        self.assertEqual(listed_live[0]['eval_id'], eval_res['eval_id'])
        loaded = store.get_eval(eval_res['eval_id'])
        self.assertIsNotNone(loaded)
        self.assertEqual(loaded['schema'], MODEL_EVAL_SCHEMA)

        # Also save an offline-only receipt and verify clean execution_mode separation
        off_res = run_v7_multi_model_eval(
            offline_modes=['v7_agent_planner'],
            online_profiles=[],
            case_ids=['BENCH-10', 'BENCH-12', 'BENCH-13'],
            repeats=1,
            allow_external_transmission=False,
            save=True,
            db_path=self.db_path,
            label='V7 Offline Planner Slice',
        )
        self.assertEqual(off_res['execution_mode'], 'offline_deterministic')
        self.assertEqual(off_res['offline_results']['v7_agent_planner']['f1'], 1.0)
        self.assertEqual(len(store.list_evals(execution_mode='offline_deterministic')), 1)
        self.assertEqual(len(store.list_evals()), 2)


if __name__ == '__main__':
    unittest.main()
