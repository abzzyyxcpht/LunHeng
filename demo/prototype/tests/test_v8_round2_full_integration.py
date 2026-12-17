# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Full-stack HTTP, CLI, Security & 13-Step Closed-Loop Integration Tests for LunHeng V8.0 Round 2."""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

DEMO_ROOT = Path(__file__).resolve().parents[2]
if str(DEMO_ROOT) not in sys.path:
    sys.path.insert(0, str(DEMO_ROOT))

from prototype.server import create_server


SAMPLE_CLINICAL_DOC = {
    'manuscript': {
        'title': 'CardioShield-Observational Cohort Evaluation',
        'paragraphs': [
            {
                'id': 'p1',
                'section': 'Abstract',
                'text': (
                    'In this retrospective observational cohort of 120 patients '
                    '(n=60 in treatment group and n=55 in control group), CardioShield '
                    'definitively proves that early therapy reduces 30-day mortality across all populations (p = 0.038).'
                ),
            },
            {
                'id': 'p2',
                'section': 'Methods',
                'text': (
                    'We reviewed electronic health records from two clinics between 2023 and 2025. '
                    'Patients were stratified into 14 post-hoc subgroup analyses without multiplicity adjustment. '
                    'Missing records were excluded without sensitivity analysis.'
                ),
            },
            {
                'id': 'p3',
                'section': 'Results',
                'text': (
                    'The primary endpoint did not reach statistical significance (HR 0.89, p = 0.24), '
                    'whereas one exploratory subgroup (18/60, 35.0%) showed nominal p = 0.038 without confidence intervals.'
                ),
            },
            {
                'id': 'p4',
                'section': 'Discussion',
                'text': (
                    'Despite the small observational sample and absence of randomization, '
                    'our results clearly demonstrate causal efficacy as universal standard of care.'
                ),
            },
        ],
    },
    'experiment': {'sites': ['Site-A', 'Site-B'], 'train_ids': [], 'test_rows': []},
    'references': [{'id': 'R1', 'title': 'CONSORT 2010', 'doi': '10.1136/bmj.c332', 'year': 2010}],
}


class V8Round2FullIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmpdir = tempfile.TemporaryDirectory(prefix='lunheng_v8r2_int_')
        db_path = Path(cls._tmpdir.name) / 'sessions.sqlite3'
        cls.server = create_server(0, 'offline-rules', db_path=db_path)
        cls.port = cls.server.server_port
        cls.base_url = f'http://127.0.0.1:{cls.port}'
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=3)
        cls._tmpdir.cleanup()

    def _http(self, method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
        url = self.base_url + path
        headers = {'Host': f'127.0.0.1:{self.port}'}
        raw = None
        if body is not None:
            raw = json.dumps(body, ensure_ascii=False).encode('utf-8')
            headers['Content-Type'] = 'application/json'
        req = Request(url, data=raw, headers=headers, method=method)
        try:
            with urlopen(req, timeout=20) as resp:
                return resp.status, json.loads(resp.read().decode('utf-8'))
        except HTTPError as err:
            payload = json.loads(err.read().decode('utf-8'))
            return err.code, payload

    def test_01_quality_rules_and_candidate_governance_http(self) -> None:
        code, data = self._http('GET', '/api/v8/quality/rules')
        self.assertEqual(code, 200)
        self.assertEqual(len(data['disciplines']), 5)
        self.assertGreaterEqual(data['total_rules'], 38)
        self.assertEqual(len(data['conflicts']), 0)

        # Submit model-proposed candidate rule -> MUST stay candidate & disabled
        cand_rule = {
            'rule_id': 'CLIN-CAND-INT-001',
            'discipline': 'clinical',
            'version': '1.0.0',
            'title_zh': '测试候选规则：随机序列隐藏披露',
            'applicable_study_types': ['rct'],
            'trigger_condition': {'always_when_applicable': False, 'any_patterns': ['randomized|随机'], 'exclude_patterns': []},
            'required_evidence': ['allocation concealment'],
            'evaluation_logic': {
                'mode': 'presence_audit',
                'satisfy_patterns': ['allocation concealment|分配隐藏'],
                'partial_patterns': [],
                'violation_patterns': [],
                'negation_patterns': [],
                'absent_status': 'not_reported',
            },
            'risk_level': 'medium',
            'evidence_sufficiency_requirement': '仅核查文本披露，未报告不推定作者未执行。',
            'exceptions': [],
            'source_basis': 'CONSORT 2010 Item 9',
            'test_cases': [
                {'name': 'pos', 'study_type': 'rct', 'text': 'Randomized patients with allocation concealment via central server.', 'expected_status': 'satisfied'},
                {'name': 'neg', 'study_type': 'rct', 'text': 'Randomized patients into two arms.', 'expected_status': 'not_reported'},
            ],
            'updated_at': '2026-12-17T00:00:00Z',
            'requires_human_confirmation': True,
        }
        code, sub = self._http('POST', '/api/v8/quality/rules/candidates', {
            'action': 'submit', 'origin': 'model_proposed', 'proposer': 'model', 'rule': cand_rule,
        })
        self.assertEqual(code, 200)
        cid = sub['candidate']['candidate_id']
        self.assertEqual(sub['candidate']['status'], 'candidate')

        # Non-author (model) approval MUST return HTTP 403
        code, denied = self._http('POST', '/api/v8/quality/rules/candidates', {
            'action': 'approve', 'candidate_id': cid, 'reviewer': 'model',
        })
        self.assertEqual(code, 403)
        self.assertIn('error', denied)

        # Run regression tests -> PASS -> author approves
        code, reg = self._http('POST', '/api/v8/quality/rules/candidates', {
            'action': 'regress', 'candidate_id': cid,
        })
        self.assertEqual(code, 200)
        self.assertTrue(reg['regression_report']['passed'])

        code, promoted = self._http('POST', '/api/v8/quality/rules/candidates', {
            'action': 'approve', 'candidate_id': cid, 'reviewer': 'author', 'note': '作者审核通过',
        })
        self.assertEqual(code, 200)
        self.assertEqual(promoted['rule']['rule_id'], 'CLIN-CAND-INT-001')

        # Check versions endpoint
        code, vers = self._http('GET', '/api/v8/quality/rules/versions?rule_id=CLIN-CAND-INT-001')
        self.assertEqual(code, 200)
        self.assertGreaterEqual(len(vers['versions']), 1)

    def test_02_quality_analyze_report_evidence_http_and_latency(self) -> None:
        t0 = time.perf_counter()
        code, qa = self._http('POST', '/api/v8/quality/analyze', {
            'document': SAMPLE_CLINICAL_DOC, 'discipline': 'clinical',
        })
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        self.assertEqual(code, 200)
        self.assertEqual(qa['discipline'], 'clinical')
        self.assertEqual(len(qa['quality_dimensions']['dimensions']), 10)
        self.assertFalse(qa['llm_called'])
        self.assertFalse(qa['auto_rewrite_applied'])
        self.assertFalse(qa['misconduct_claimed'])
        self.assertLess(elapsed_ms, 2500.0)

        code, rep = self._http('POST', '/api/v8/quality/report', {'analysis': qa})
        self.assertEqual(code, 200)
        self.assertIn('十维科研质量独立评估', rep['markdown'])
        self.assertTrue(rep['structured_summary']['single_composite_score_suppressed'])

        code, ev = self._http('POST', '/api/v8/quality/evidence', {'analysis': qa, 'document': SAMPLE_CLINICAL_DOC})
        self.assertEqual(code, 200)
        self.assertGreater(ev['total_evidence_cards'], 0)
        card = ev['decision_cards'][0]
        for k in ('why_triggered', 'supporting_evidence', 'rules_applied', 'unknown_information',
                  'counter_evidence', 'revision_rationale', 'author_confirmation_needed'):
            self.assertIn(k, card)

    def test_03_experts_route_execute_counter_adjudicate_budget_http(self) -> None:
        code, route_res = self._http('POST', '/api/v8/experts/route', {
            'research_question': '核查统计样本量与因果推断越界',
            'issue': 'p=0.038 亚组显著且宣称因果确证',
            'document': SAMPLE_CLINICAL_DOC,
            'discipline': 'clinical',
            'risk_level': 'high',
        })
        self.assertEqual(code, 200)
        self.assertTrue(route_res['execution_plan']['dag_validation']['valid'])
        self.assertTrue(route_res['counter_review_triggered'])
        self.assertIn('independent_counter_reviewer', route_res['selected_experts'])

        code, ex = self._http('POST', '/api/v8/experts/execute', {
            'research_question': '核查统计样本量与因果推断越界',
            'issue': 'p=0.038 亚组显著且宣称因果确证',
            'document': SAMPLE_CLINICAL_DOC,
            'discipline': 'clinical',
            'risk_level': 'high',
            'allow_live_model': False,
        })
        self.assertEqual(code, 200)
        self.assertEqual(ex['status'], 'completed')
        self.assertFalse(ex['adjudication']['majority_vote_used'])
        self.assertIn('独立性未充分确认', ex['independence_label_zh'])
        self.assertIsNone(ex['telemetry']['actual_tokens'])
        self.assertIsNone(ex['telemetry']['actual_cost_usd'])
        self.assertFalse(ex['auto_ticket_closure'])

        code, traces = self._http('GET', f"/api/v8/experts/traces?run_id={ex['run_id']}")
        self.assertEqual(code, 200)
        self.assertTrue(traces['found'])

        code, budget = self._http('GET', '/api/v8/experts/budget?probe_workswarm=0')
        self.assertEqual(code, 200)
        self.assertIn('model_status', budget)
        self.assertTrue(budget['honesty_guarantees']['offline_tokens_always_null'])

    def test_04_full_13_step_closed_loop_and_hard_gates(self) -> None:
        pid = 'proj_alpha_closed_loop'
        # Steps 1-5: Analyze -> Quality V2 -> Dynamic Experts & Counter-Review -> Ticket V2 -> Explainable Decisions
        code, pipe1 = self._http('POST', '/api/v8/workspace/pipeline', {
            'stage': 'analyze',
            'project_id': pid,
            'manuscript_key': 'cardioshield_v1',
            'document': SAMPLE_CLINICAL_DOC,
            'discipline': 'clinical',
        })
        self.assertEqual(code, 200)
        self.assertGreater(len(pipe1['tickets']), 0)
        self.assertTrue(pipe1['ticket_audit_chain']['valid'])
        self.assertFalse(pipe1['submission_readiness']['predicts_acceptance'])
        self.assertIsNone(pipe1['submission_readiness']['acceptance_probability'])

        first_tid = pipe1['tickets'][0]['ticket_id']

        # Security/Epistemic Gate: model CANNOT close ticket -> HTTP 403
        code, m_denied = self._http('POST', '/api/v8/tickets', {
            'action': 'transition',
            'project_id': pid,
            'ticket_id': first_tid,
            'to_status': 'Resolved',
            'actor': 'model',
            'note': '模型试图自动关闭工单',
        })
        self.assertEqual(code, 403)
        self.assertIn('error', m_denied)

        # Verbal-only explanation without modifying manuscript MUST NOT resolve tickets
        code, verbal_res = self._http('POST', '/api/v8/workspace/pipeline', {
            'stage': 'revise_recheck',
            'project_id': pid,
            'manuscript_key': 'cardioshield_v1',
            'original_document': SAMPLE_CLINICAL_DOC,
            'revised_document': copy.deepcopy(SAMPLE_CLINICAL_DOC),
            'previous_quality_report': pipe1['quality_analysis'],
            'author_response': '仅口头回应，不修改稿件正文。',
            'author_confirmed': True,
        })
        self.assertEqual(code, 200)
        resolved_verbal = [t for t in verbal_res['updated_tickets'] if t['status'] == 'Resolved']
        self.assertEqual(len(resolved_verbal), 0)

        # Substantive revision fixing sample sum, causal wording, confidence intervals, and limitations
        revised_doc = copy.deepcopy(SAMPLE_CLINICAL_DOC)
        revised_doc['manuscript']['paragraphs'][0]['text'] = (
            'In this retrospective observational cohort of 120 patients '
            '(n=60 in treatment group and n=60 in control group), early biomarker-guided therapy '
            'was associated with lower 30-day mortality in an exploratory subgroup (HR 0.72, 95% CI 0.53-0.98, p = 0.038); '
            'causal inference cannot be established without a prospective randomized controlled trial.'
        )
        revised_doc['manuscript']['paragraphs'][1]['text'] = (
            'We reviewed electronic health records from two clinics between 2023 and 2025 under IRB ethics approval '
            '(IRB-2023-089) with pre-registered protocol (NCT05999999) and informed consent waiver. '
            'Multiple subgroup comparisons were adjusted via Benjamini-Hochberg FDR correction. '
            'Missing data (4.2%) were handled by multiple imputation with sensitivity analysis.'
        )
        revised_doc['manuscript']['paragraphs'][2]['text'] = (
            'The primary composite endpoint did not reach statistical significance (HR 0.89, 95% CI 0.73-1.08, p = 0.24), '
            'and exploratory subgroup results (18/60, 30.0%) are reported strictly as hypothesis-generating with effect sizes and 95% CI.'
        )
        revised_doc['manuscript']['paragraphs'][3]['text'] = (
            'Limitations: Because this study is a small retrospective observational cohort without randomization or blinding, '
            'residual confounding may persist and findings are limited to similar regional clinics pending external RCT validation.'
        )

        # Compute Revision Impact Graph directly
        code, impact = self._http('POST', '/api/v8/workspace/impact', {
            'original_document': SAMPLE_CLINICAL_DOC,
            'revised_document': revised_doc,
            'tickets': pipe1['tickets'],
            'quality_report': pipe1['quality_analysis'],
            'expert_result': pipe1['expert_collaboration'],
        })
        self.assertEqual(code, 200)
        self.assertEqual(len(impact['changed_paragraphs']), 4)
        self.assertIn('minimal_recheck_plan', impact)

        # Execute full targeted revise_recheck pipeline with author confirmation
        code, pipe2 = self._http('POST', '/api/v8/workspace/pipeline', {
            'stage': 'revise_recheck',
            'project_id': pid,
            'manuscript_key': 'cardioshield_v1',
            'original_document': SAMPLE_CLINICAL_DOC,
            'revised_document': revised_doc,
            'previous_quality_report': pipe1['quality_analysis'],
            'previous_expert_result': pipe1['expert_collaboration'],
            'author_response': '已逐项修订样本量总和、补全 95% CI 与 FDR 校正、降调因果措辞并补充局限性。',
            'author_confirmed': True,
        })
        self.assertEqual(code, 200)
        self.assertTrue(pipe2['ticket_audit_chain']['valid'])
        resolved_after = [t for t in pipe2['tickets'] if t['status'] == 'Resolved']
        self.assertGreater(len(resolved_after), 0)
        self.assertGreater(pipe2['decision_memory_summary']['total_records'], 0)

        # Project Isolation Check: Project B MUST see 0 decisions & 0 tickets from Project A
        code, mem_b = self._http('GET', '/api/v8/workspace/memory?project_id=proj_beta_isolated')
        self.assertEqual(code, 200)
        self.assertEqual(len(mem_b['records']), 0)

        # Privacy Hard Gate: external_training_allowed=True MUST return HTTP 403
        code, priv_err = self._http('POST', '/api/v8/workspace/memory', {
            'project_id': pid,
            'author_action': 'adopted_revision',
            'external_training_allowed': True,
        })
        self.assertEqual(code, 403)
        self.assertIn('error', priv_err)

    def test_05_benchmarks_separation_v7_vs_r1_vs_r2(self) -> None:
        code, ov = self._http('GET', '/api/v8/benchmarks/overview')
        self.assertEqual(code, 200)
        self.assertEqual(ov['v7_frozen_baseline_cases'], 39)
        self.assertEqual(ov['v8_independent_cases_total'], 44)  # Round 1 backward compatibility
        self.assertEqual(ov['v8_round2_cases_total'], 36)       # 20 Quality V2 + 16 Expert Collab V2

        code, run_r2 = self._http('POST', '/api/v8/benchmarks/run', {'suite': 'round2'})
        self.assertEqual(code, 200)
        self.assertEqual(run_r2['llm_calls'], 0)
        self.assertEqual(run_r2['external_network_calls'], 0)
        self.assertTrue(run_r2['results']['quality_v2']['summary']['all_passed'])
        self.assertEqual(run_r2['results']['quality_v2']['summary']['total_cases'], 20)
        self.assertTrue(run_r2['results']['expert_collab_v2']['summary']['all_passed'])
        self.assertEqual(run_r2['results']['expert_collab_v2']['summary']['total_cases'], 16)

    def test_06_all_7_round2_cli_subcommands(self) -> None:
        env = dict(os.environ)
        env['PYTHONIOENCODING'] = 'utf-8'
        cli_cmds = [
            ['v8-quality-rules'],
            ['v8-quality-analyze', '--discipline', 'clinical'],
            ['v8-quality-report', '--discipline', 'engineering_cs'],
            ['v8-expert-route', '--discipline', 'clinical', '--risk', 'high'],
            ['v8-expert-review', '--discipline', 'clinical', '--risk', 'high'],
            ['v8-counter-review', '--discipline', 'clinical', '--risk', 'high'],
            ['v8-expert-trace', '--budget'],
            ['v8-benchmark', '--suite', 'round2'],
        ]
        for args in cli_cmds:
            proc = subprocess.run(
                [sys.executable, '-m', 'prototype.cli', *args],
                cwd=str(DEMO_ROOT),
                env=env,
                capture_output=True,
                text=True,
                encoding='utf-8',
                timeout=30,
            )
            self.assertEqual(proc.returncode, 0, msg=f'CLI {args} failed: {proc.stderr}\n{proc.stdout}')
            self.assertTrue(proc.stdout.strip(), msg=f'CLI {args} produced empty stdout')


if __name__ == '__main__':
    unittest.main(verbosity=2)
