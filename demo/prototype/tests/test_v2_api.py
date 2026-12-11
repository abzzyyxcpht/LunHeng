import base64
import json
import tempfile
import threading
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request
from pathlib import Path
from prototype.server import create_server


class V2ApiTests(unittest.TestCase):
    def setUp(self):
        root = Path(__file__).resolve().parents[2] / 'build/tests'
        root.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=root)
        self.server = create_server(0, db_path=Path(self.temp.name) / 'sessions.db')
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f'http://127.0.0.1:{self.server.server_port}'

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.temp.cleanup()

    def request(self, path, data=None):
        req = urllib.request.Request(self.url + path, data=None if data is None else json.dumps(data).encode(), headers={'Content-Type': 'application/json'})
        try:
            with urllib.request.urlopen(req, timeout=10) as result:
                return result.status, json.load(result)
        except urllib.error.HTTPError as exc:
            return exc.code, json.load(exc)

    def test_import_returns_paragraphs_and_hash(self):
        status, result = self.request('/api/import', {'filename': 'paper.md', 'content_base64': base64.b64encode('# Paper\n\nOur evidence is limited.'.encode()).decode()})
        self.assertEqual(status, 200)
        self.assertTrue(result['document']['manuscript']['paragraphs'])
        self.assertTrue(result['provenance'])

    def test_bad_base64_is_input_error(self):
        self.assertEqual(self.request('/api/import', {'filename': 'paper.md', 'content_base64': 'not valid!!'})[0], 400)

    def test_semantic_requires_explicit_consent(self):
        _, doc = self.request('/api/sample')
        self.assertEqual(self.request('/api/semantic', {'input': doc})[0], 400)

    def test_model_status_never_returns_key(self):
        status, result = self.request('/api/model-status')
        self.assertEqual(status, 200)
        self.assertNotIn('api_key', result)
        self.assertNotIn('sk-', json.dumps(result))

    def test_saved_session_loads_same_review(self):
        _, doc = self.request('/api/sample')
        _, review = self.request('/api/review', doc)
        status, saved = self.request('/api/sessions', {'review': review})
        self.assertEqual(status, 200)
        self.assertEqual(self.request('/api/sessions/' + saved['id'])[1]['review'], review)
        self.assertEqual(len(self.request('/api/sessions')[1]['sessions']), 1)

    def test_experiment_csv_import(self):
        status, data = self.request('/api/experiment', {'content': 'id,split,y_true,y_pred\nA,train,,\nB,test,1,1\n'})
        self.assertEqual(status, 200)
        self.assertEqual(data['experiment']['train_ids'], ['A'])

    def test_missing_job_returns_not_found(self):
        self.assertEqual(self.request('/api/jobs/' + 'a' * 32)[0], 404)

    def test_bad_model_configuration_returns_safe_json(self):
        from prototype.model_adapter import ModelError
        with patch('prototype.model_adapter.model_status', side_effect=ModelError('invalid_config', 'safe')):
            status, result = self.request('/api/model-status')
        self.assertEqual(status, 503)
        self.assertIn('error', result)


if __name__ == '__main__':
    unittest.main()
