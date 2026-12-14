"""TDD tests for openJiuwen Ecosystem Hub telemetry, live VerbatimEvidenceRail sandbox, and built-in fixture loader."""
from __future__ import annotations

import json
from pathlib import Path
import tempfile
import threading
import unittest
import urllib.request

import prototype  # noqa: F401
from prototype.engine import sample_input
from prototype.server import create_server


class EcosystemHubAPITests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix='lunheng-ecohub-test-')
        self.server = create_server(0, 'offline-rules', db_path=Path(self._tmp.name) / 'sessions.sqlite3')
        self.port = self.server.server_port
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        self._tmp.cleanup()

    def _get(self, path: str) -> dict:
        with urllib.request.urlopen(f'http://127.0.0.1:{self.port}{path}', timeout=15) as r:
            return json.loads(r.read().decode('utf-8'))

    def _post(self, path: str, body: dict) -> dict:
        req = urllib.request.Request(
            f'http://127.0.0.1:{self.port}{path}',
            data=json.dumps(body, ensure_ascii=False).encode('utf-8'),
            headers={'Content-Type': 'application/json', 'Origin': f'http://127.0.0.1:{self.port}'},
            method='POST',
        )
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read().decode('utf-8'))

    def test_ecosystem_telemetry_reports_7_sdk_integrations_6_assets_and_2_prs(self):
        data = self._get('/api/ecosystem-telemetry')
        self.assertEqual(len(data['sdk_integrations']), 7)
        self.assertEqual(len(data['hub_assets']), 6)
        self.assertTrue(all(a['verified'] for a in data['hub_assets']))
        self.assertEqual(len(data['upstream_contributions']), 2)
        pr_nums = {p['pr_number'] for p in data['upstream_contributions']}
        self.assertEqual(pr_nums, {3729, 3731})
        self.assertGreaterEqual(len(data['sandbox_presets']), 3)
        self.assertGreaterEqual(len(data['connector_sandbox_presets']), 4)

    def test_connector_sandbox_and_rebuttal_draft_and_benchmark_endpoints(self):
        ssrf = self._post('/api/connector-sandbox', {'preset_id': 'ssrf_attack_blocked'})
        self.assertTrue(ssrf['ok'])
        self.assertTrue(ssrf['anti_ssrf_triggered'])
        self.assertTrue(ssrf['blocked'])

        bench = self._get('/api/benchmark-telemetry')
        self.assertEqual(bench['open_corpus']['total_papers'], 8)
        self.assertGreaterEqual(len(bench['live_replay']['trace_steps']), 8)

        doc = sample_input()
        rev = self._post('/api/review', doc)
        letter = self._post('/api/rebuttal-draft', {'review': rev, 'document': doc, 'style': 'academic_zh'})
        self.assertTrue(letter['ok'])
        self.assertIn('[E1]', letter['content'])

    def test_v4_sandbox_patch_debate_matrix_evolution_ab_and_version_compare_endpoints(self):
        # 1. Sandbox What-If Patch Recheck on real QASPER mutated fixture
        qasper = self._post('/api/load-fixture', {'fixture_id': 'qasper_mutated'})['document']
        target_p = next(p for p in qasper['manuscript']['paragraphs'] if '92.4%' in p.get('text', ''))
        patch_res = self._post('/api/sandbox-patch-recheck', {
            'document': qasper,
            'edits': [{'target_type': 'paragraph', 'paragraph_id': target_p['id'], 'target_quote': '92.4%', 'replacement_text': '91.4%'}],
        })
        self.assertTrue(patch_res['sandbox_only'])
        self.assertEqual(patch_res['counts_after']['confirmed'], 0)
        self.assertIn('ledger.table_conflict.accuracy.test.auditprobe', [f['id'] for f in patch_res['closed_findings']])

        # 2. Swarm Debate Matrix (Majority Vote vs One-Vote Veto proof)
        debate = self._post('/api/swarm-debate-matrix', {})
        self.assertEqual(debate['schema_version'], 'lunheng.debate-matrix.v1')
        self.assertGreaterEqual(debate['counterfactual_summary']['dissents_preserved_by_lunheng'], 1)
        self.assertGreaterEqual(len(debate['heterogeneous_routing']['presets']), 4)

        # 3. Self-Evolution A/B Regression Gate (approve good, block toxic)
        good_ab = self._post('/api/evolution/ab-evaluate', {'preset_id': 'safe_qualifier'})
        self.assertEqual(good_ab['verdict'], 'RECOMMEND_APPROVE')
        bad_ab = self._post('/api/evolution/ab-evaluate', {'preset_id': 'unsafe_regression'})
        self.assertEqual(bad_ab['verdict'], 'BLOCK_REGRESSION')

        # 4. Cross-Version QASPER Audit Comparator
        cmp_res = self._post('/api/sessions/compare', {'mode': 'qasper_demo'})
        self.assertGreaterEqual(len(cmp_res['resolved_findings']), 1)
        self.assertEqual(cmp_res['metrics']['confirmed_delta'], -1)
        self.assertEqual(cmp_res['new_findings'], [])

    def test_v5_projects_readiness_planner_and_consistency_network_endpoints(self):
        # 1. Multi-Project SQLite Workspace CRUD + checklist
        snap0 = self._get('/api/projects')
        self.assertGreaterEqual(len(snap0['projects']), 1)
        created = self._post('/api/projects', {'name': 'NeurIPS 2026 投稿', 'venue_target': 'NeurIPS', 'tags': ['NLP', 'V5']})
        pid = created['project']['id']
        chk = self._post('/api/projects/checklist', {'action': 'add', 'project_id': pid, 'title': '补齐伦理声明'})
        self.assertEqual(chk['item']['project_id'], pid)

        # 2. 12-Dimension Pre-Submission Readiness + Consistency Network on QASPER mutated
        qasper = self._post('/api/load-fixture', {'fixture_id': 'qasper_mutated'})['document']
        rev = self._post('/api/review', qasper)
        ready = self._post('/api/submission-readiness', {'document': qasper, 'review': rev})
        self.assertEqual(ready['summary']['checked_total'], 12)
        net = self._post('/api/consistency-network', {'document': qasper, 'review': rev})
        self.assertEqual(net['schema_version'], 'lunheng.consistency-network.v1')
        self.assertGreaterEqual(len(net['sections']), 3)
        self.assertGreaterEqual(len(net['claim_matrix']), 5)

        # 3. Autonomous Research Task Planner: Pause after step 1 -> Resume -> Completed!
        paused = self._post('/api/agent/plan-execute', {
            'goal': '全面核查统计样本量一致性、投稿前合规就绪与审稿回复信',
            'document': qasper,
            'pause_after_step': 1,
        })
        self.assertEqual(paused['status'], 'paused')
        resumed = self._post('/api/agent/tasks/resume', {'task_id': paused['task_id'], 'document': qasper})
        self.assertEqual(resumed['status'], 'completed')
        tasks_list = self._get('/api/agent/tasks')
        self.assertTrue(any(t['task_id'] == paused['task_id'] for t in tasks_list['tasks']))

        # 4. Natural-Language Agent Command Router
        routed = self._post('/api/agent/command-route', {'query': '生成审稿回复信'})
        self.assertTrue(routed['matched'])

    def test_rail_sandbox_catches_hallucination_authority_violation_and_tool_jailbreak(self):
        doc = sample_input()
        p0 = doc['manuscript']['paragraphs'][0]
        res = self._post('/api/rail-sandbox', {
            'document': doc,
            'tool_name': 'shell_exec',
            'answer_text': '已自动关闭工单并建议直接录用。',
            'citations': [
                {'paragraph_id': p0['id'], 'quote': p0['text'][:24]},
                {'paragraph_id': p0['id'], 'quote': 'NON_EXISTENT_FABRICATED_QUOTE_999'},
            ],
        })
        self.assertTrue(res['ok'])
        self.assertTrue(res['tool_blocked'])
        self.assertEqual(len(res['verified_citations']), 1)
        self.assertEqual(len(res['rejected_citations']), 1)
        self.assertEqual(res['rejected_citations'][0]['reason_code'], 'span_unbound')
        self.assertGreaterEqual(res['rail_audit']['authority_violations'], 2)

    def test_load_built_in_fixtures_real_qasper_and_casimir(self):
        listing = self._get('/api/fixtures')
        ids = {f['id'] for f in listing['fixtures']}
        self.assertTrue({'qasper_mutated', 'casimir_original', 'synthetic_benchmark'}.issubset(ids))
        loaded = self._post('/api/load-fixture', {'fixture_id': 'casimir_original'})
        self.assertEqual(loaded['fixture_id'], 'casimir_original')
        self.assertIn('CASIMIR', loaded['document']['manuscript']['title'])
        self.assertGreater(len(loaded['document']['manuscript']['paragraphs']), 50)


if __name__ == '__main__':
    unittest.main()
