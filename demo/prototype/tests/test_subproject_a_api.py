"""TDD tests for Sub-project A local HTTP APIs (model config, ReAct investigator, dual-track swarm, experience)."""
import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib import error, request
from unittest.mock import patch

import prototype  # noqa: F401
from prototype.engine import review, sample_input, sample_revision
from prototype.server import create_server


class SubprojectAAPITests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.env = patch.dict('os.environ', {'LUNHENG_API_KEY': '', 'LOCALAPPDATA': self.tmp.name})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.db_path = Path(self.tmp.name) / 'sessions.sqlite3'
        self.server = create_server(0, 'offline-rules', db_path=self.db_path)
        self.port = self.server.server_port
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        self.tmp.cleanup()

    def _req(self, method: str, path: str, body: dict | None = None):
        url = f'http://127.0.0.1:{self.port}{path}'
        data = json.dumps(body, ensure_ascii=False).encode('utf-8') if body is not None else None
        headers = {'Content-Type': 'application/json'} if data is not None else {}
        req = request.Request(url, data=data, headers=headers, method=method)
        try:
            with request.urlopen(req, timeout=30) as resp:
                return resp.status, json.loads(resp.read().decode('utf-8'))
        except error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode('utf-8'))

    def test_model_config_get_and_save_local_override_without_exposing_key(self):
        status, data = self._req('GET', '/api/model-config')
        self.assertEqual(status, 200)
        self.assertIn('presets', data)
        self.assertIn('protocol', data)

        status, saved = self._req('POST', '/api/model-config', {
            'provider': 'OpenAI-Compatible',
            'protocol': 'openai',
            'base_url': 'https://opencode.ai/zen/go',
            'model': 'deepseek-v4.1-flash',
        })
        self.assertEqual(status, 200)
        self.assertEqual(saved['model'], 'deepseek-v4.1-flash')
        self.assertEqual(saved['protocol'], 'openai')
        self.assertNotIn('api_key', saved)
        self.assertEqual(self._req('GET', '/api/model-status')[1]['base_url'], saved['base_url'])

    def test_new_destination_requires_explicit_credential_choice(self):
        with patch.dict('os.environ', {'LUNHENG_API_KEY': 'isolated-test-credential'}), \
                patch('prototype.llm_bridge.test_model_connection') as probe:
            config = {'base_url': 'https://example.invalid/v1', 'model': 'test'}
            self.assertEqual(self._req('POST', '/api/model-test', config)[0], 400)
            self.assertEqual(self._req('POST', '/api/model-config', config)[0], 400)
            probe.assert_not_called()
            self.assertFalse(self.server.local_model_config_path.exists())
            self.assertEqual(self._req('POST', '/api/model-config', {**config, 'reuse_key_for': config['base_url']})[0], 200)

    def test_failed_credential_save_preserves_configuration(self):
        from prototype.key_store import KeyStoreError
        with patch('prototype.key_store.set_api_key', side_effect=KeyStoreError('无法写入本机 DPAPI 密钥库。')):
            status, _ = self._req('POST', '/api/model-config', {'model': 'test', 'api_key': 'test-only'})
        self.assertEqual(status, 400)
        self.assertFalse(self.server.local_model_config_path.exists())

    def test_offline_receipt_binds_statistics_to_verified_review(self):
        rev = review(sample_input())
        body = {'session': {'review': rev}, 'prompt': '定位未决工单。', 'allow_model': False}
        with patch('prototype.key_store.get_api_key', side_effect=AssertionError('local only')):
            self.assertEqual(self._req('POST', '/api/agent/investigate', {**body, 'allow_model': 'false'})[0], 400)
            status, result = self._req('POST', '/api/agent/investigate', body)
        self.assertEqual(status, 200)
        status, evolved = self._req('POST', '/api/experience/evolve', {'investigation_id': result['investigation_id']})
        self.assertEqual(status, 200)
        metrics = evolved['proposal']['trigger_metrics']
        self.assertEqual(metrics['chain_head'], rev['integrity']['chain_head'])
        self.assertEqual(metrics['citations_checked'], result['rail_audit']['citations_checked'])
        prop = evolved['proposal']['id']
        for decision, expected in [('rollback', 400), ('approve', 200), ('reject', 400), ('rollback', 200), ('approve', 400)]:
            self.assertEqual(self._req('POST', '/api/experience/decision', {'proposal_id': prop, 'decision': decision})[0], expected)

    def test_investigate_endpoint_offline_fallback(self):
        doc = sample_input()
        rev = review(doc)
        status, res = self._req('POST', '/api/agent/investigate', {
            'session': {'review': rev, 'history': [rev]},
            'prompt': '帮我定位尚未解决的问题',
            'allow_model': False,
        })
        self.assertEqual(status, 200)
        self.assertEqual(res['mode'], 'local-deterministic-fallback')
        self.assertIn('rail_audit', res)
        self.assertIn('trace', res)

    def test_experience_crud_evolution_and_decision_flow(self):
        status, added = self._req('POST', '/api/experience', {
            'category': 'false_positive_pattern',
            'title': 'large/small 规模修饰词',
            'pattern_text': 'large test 3,733 vs small test 1,062',
            'guidance': '区分不同规模子集测试集，避免误合并。',
            'source_finding_id': 'ledger.count_conflict.sample.test',
        })
        self.assertEqual(status, 200)
        exp_id = added['experience']['id']

        status, snap = self._req('GET', '/api/experience')
        self.assertEqual(status, 200)
        self.assertEqual(len(snap['experiences']), 1)

        status, evo = self._req('POST', '/api/experience/evolve', {
            'rail_stats': {'citations_rejected': 1, 'citations_checked': 3},
        })
        self.assertEqual(status, 200)
        prop_id = evo['proposal']['id']
        self.assertEqual(evo['proposal']['status'], 'pending')

        status, decided = self._req('POST', '/api/experience/decision', {
            'proposal_id': prop_id,
            'decision': 'approve',
        })
        self.assertEqual(status, 200)
        self.assertEqual(decided['proposal']['status'], 'approved')
        self.assertEqual(decided['active_evolution_version'], 1)

        status, rolled = self._req('POST', '/api/experience/decision', {
            'proposal_id': prop_id,
            'decision': 'rollback',
        })
        self.assertEqual(status, 200)
        self.assertEqual(rolled['active_evolution_version'], 0)

        status, deleted = self._req('DELETE', f'/api/experience/{exp_id}')
        self.assertEqual(status, 200)
        self.assertTrue(deleted['deleted'])

    def test_agentic_workflow_list_endpoint_is_available(self):
        status, data = self._req('GET', '/api/agentic-workflows')
        self.assertEqual(status, 200)
        self.assertIn('runs', data)


if __name__ == '__main__':
    unittest.main()
