import base64
import hashlib
import json
import threading
import unittest
import urllib.request
import urllib.error
import http.client
from pathlib import Path

from prototype.server import create_server


class HTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = create_server(0)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f'http://127.0.0.1:{cls.server.server_port}'

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def request(self, route, data=None, headers=None):
        payload = json.dumps(data).encode() if data is not None else None
        req = urllib.request.Request(self.base + route, payload, headers or {'Content-Type': 'application/json'})
        with urllib.request.urlopen(req) as response:
            return json.load(response)

    def test_recheck_changes_use_only_the_linked_previous_review(self):
        original = self.request('/api/review', self.request('/api/sample'))
        revised = self.request('/api/rebuttal', {
            'review': original, 'input': self.request('/api/sample-revision'), 'response': '核对实验清单并修改报告。'})
        route = '/api/recheck-changes'
        changes = self.request(route, {'review': revised, 'history': [original]})
        self.assertEqual(changes['status'], 'available')
        self.assertEqual(changes['before']['input_hash'], original['input_hash'])
        self.assertEqual(changes['after']['input_hash'], revised['input_hash'])
        self.assertEqual({item['id'] for item in changes['items']}, set(revised['rebuttal']['closed_ids']))
        missing = self.request(route, {'review': revised, 'history': []})
        self.assertEqual(missing['status'], 'missing_previous')
        self.assertTrue(all(not item['evidence'] for item in missing['items']))
        original['input_snapshot']['manuscript']['title'] = '被改过的历史材料'
        with self.assertRaises(urllib.error.HTTPError) as altered:
            self.request(route, {'review': revised, 'history': [original]})
        self.assertEqual(altered.exception.code, 400)

    def test_full_review_and_revision(self):
        original = self.request('/api/sample')
        result = self.request('/api/review', original)
        self.assertEqual(result['summary']['confirmed'], 3)
        revised = self.request('/api/sample-revision')
        result2 = self.request('/api/rebuttal', {'review': result, 'input': revised, 'response': '补交记录'})
        self.assertEqual(result2['summary']['resolved'], 3)

    def test_example_files_are_original_attachments(self):
        demo = Path(__file__).resolve().parents[2]
        examples = (
            ('latex-original', 'prototype/data/latex_showcase.tex', 'application/x-tex'),
            ('latex-revised', 'prototype/data/latex_showcase_revised.tex', 'application/x-tex'),
            ('word-original', 'examples/XNet_初稿.docx', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'),
            ('word-revised', 'examples/XNet_修订稿.docx', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'),
            ('qasper', 'prototype/data/public_papers/2021.naacl-main.365.pdf', 'application/pdf'),
            ('claim-audit', 'examples/数值主张摘录_离线演示.json', 'application/json'),
        )
        reviewed = None
        for name, relative, mime in examples:
            with self.subTest(name=name):
                path = demo / relative
                with urllib.request.urlopen(self.base + '/api/examples/' + name) as response:
                    data = response.read()
                    self.assertEqual(response.headers.get_content_type(), mime)
                    self.assertEqual(response.headers.get_filename(), path.name)
                    self.assertEqual(response.headers['Content-Length'], str(len(data)))
                self.assertEqual(data, path.read_bytes())
                if name == 'claim-audit':
                    saved = self.request('/api/import-audit', {'audit': json.loads(data)})
                    self.assertTrue(saved['claim_extractions'])
                    self.assertEqual(saved['review']['input_hash'], saved['history'][-1]['input_hash'])
                    continue
                result = self.request('/api/import', {
                    'filename': path.name, 'content_base64': base64.b64encode(data).decode('ascii')})
                self.assertEqual(result['provenance']['sha256'], hashlib.sha256(data).hexdigest())
                if name in ('latex-original', 'word-original'):
                    reviewed = self.request('/api/review', result['document'])
                    self.assertEqual(reviewed['summary']['confirmed'], 4 if name == 'latex-original' else 1)
                elif name in ('latex-revised', 'word-revised'):
                    revision = self.request('/api/rebuttal', {'review': reviewed, 'input': result['document']})
                    self.assertEqual((revision['summary']['confirmed'], len(revision['rebuttal']['closed_ids'])),
                                     (0, reviewed['summary']['confirmed']))
                else:
                    self.assertEqual(result['provenance']['page_count'], 12)

    def test_example_lookup_only_serves_known_ids(self):
        for route in ('/api/examples', '/api/examples/', '/api/examples/unknown', '/api/examples/latex_showcase.tex'):
            with self.subTest(route=route), self.assertRaises(urllib.error.HTTPError) as caught:
                self.request(route)
            self.assertEqual(caught.exception.code, 404)

    def test_foreign_origin_rejected(self):
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.request('/api/review', {}, {'Content-Type': 'application/json', 'Origin': 'https://example.com'})
        self.assertEqual(caught.exception.code, 403)

    def test_invalid_request_returns_json_error(self):
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.request('/api/review', {'unexpected': 'value'})
        self.assertEqual(caught.exception.code, 400)
        self.assertIn('error', json.load(caught.exception))

    def test_huge_numeric_input_returns_400(self):
        document = self.request('/api/sample')
        document['experiment']['reported_accuracy'] = 10 ** 400
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.request('/api/review', document)
        self.assertEqual(caught.exception.code, 400)

    def test_nested_reference_locator_returns_400(self):
        document = self.request('/api/sample')
        document['references'][0]['paragraph_id'] = {'id': 'P4'}
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.request('/api/review', document)
        self.assertEqual(caught.exception.code, 400)

    def test_json_media_type_is_case_insensitive_and_exact(self):
        document = self.request('/api/sample')
        result = self.request('/api/review', document, {'Content-Type': 'Application/JSON; charset=UTF-8'})
        self.assertEqual(result['version'], 1)
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.request('/api/review', document, {'Content-Type': 'text/application/json'})
        self.assertEqual(caught.exception.code, 415)

    def test_absolute_form_rebuttal_uses_same_route(self):
        initial = self.request('/api/review', self.request('/api/sample'))
        connection = http.client.HTTPConnection('127.0.0.1', self.server.server_port)
        try:
            connection.request('POST', self.base + '/api/rebuttal?view=1',
                               json.dumps({'review': initial}), {'Content-Type': 'application/json'})
            response = connection.getresponse()
            payload = json.load(response)
            self.assertEqual(response.status, 200, payload)
            self.assertEqual(payload['version'], 2)
        finally:
            connection.close()

    def test_server_bound_to_loopback(self):
        self.assertEqual(self.server.server_address[0], '127.0.0.1')

    def test_static_traversal_http(self):
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.request('/%2e%2e/engine.py')
        self.assertEqual(caught.exception.code, 404)

    def test_no_evidence_deletion_closes_issue(self):
        original = self.request('/api/sample')
        result = self.request('/api/review', original)
        original['experiment']['test_rows'] = []
        result2 = self.request('/api/rebuttal', {'review': result, 'input': original})
        self.assertEqual(result2['summary']['resolved'], 0)


if __name__ == '__main__':
    unittest.main()
