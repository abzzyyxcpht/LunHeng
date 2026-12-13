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
