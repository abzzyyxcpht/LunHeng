"""Real HTTP checks for the loopback application's browser trust boundary."""
import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from prototype.engine import review, sample_input
from prototype.server import create_server, MAX_BODY, MAX_IMPORT_BODY


class RequestBoundaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).resolve().parents[2] / 'build/tests'
        root.mkdir(parents=True, exist_ok=True)
        cls.temp = tempfile.TemporaryDirectory(dir=root)
        cls.server = create_server(0, db_path=Path(cls.temp.name) / 'sessions.db')
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.port = cls.server.server_port
        cls.authority = f'127.0.0.1:{cls.port}'
        cls.document = sample_input()
        cls.document['manuscript']['title'] = 'PRIVATE_BOUNDARY_TEST_ONLY'
        cls.session_id = cls.server.session_store.save({'review': review(cls.document)})
        cls.server.jobs.jobs['boundary-test'] = {
            'job_id': 'boundary-test', 'state': 'completed',
            'result': {'document': 'PRIVATE_BOUNDARY_TEST_ONLY'},
        }

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()
        cls.temp.cleanup()

    def request(self, method, path, hosts=None, origins=()):
        body = json.dumps(self.document).encode() if method == 'POST' else None
        connection = http.client.HTTPConnection('127.0.0.1', self.port, timeout=5)
        try:
            connection.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
            for host in [self.authority] if hosts is None else hosts:
                connection.putheader('Host', host)
            for origin in origins:
                connection.putheader('Origin', origin)
            if body is not None:
                connection.putheader('Content-Type', 'application/json')
                connection.putheader('Content-Length', str(len(body)))
            connection.endheaders(body)
            response = connection.getresponse()
            return response.status, response.read().decode('utf-8')
        finally:
            connection.close()

    def test_localhost_and_loopback_allow_get_and_post(self):
        for hostname in ('127.0.0.1', 'localhost', 'LOCALHOST'):
            authority = f'{hostname}:{self.port}'
            for method, path in (('GET', '/api/sessions'), ('POST', '/api/review')):
                for origins in ((), (f'http://{hostname.lower()}:{self.port}',)):
                    with self.subTest(host=authority, method=method, origins=origins):
                        status, _ = self.request(method, path, [authority], origins)
                        self.assertEqual(status, 200)

    def test_foreign_host_cannot_read_sessions_jobs_or_static_page(self):
        for path in ('/api/sessions', '/api/sessions/' + self.session_id,
                     '/api/jobs/boundary-test', '/'):
            with self.subTest(path=path):
                status, body = self.request('GET', path, [f'attacker.invalid:{self.port}'])
                self.assertEqual(status, 403)
                self.assertNotIn('PRIVATE_BOUNDARY_TEST_ONLY', body)

    def test_foreign_host_cannot_post_without_origin(self):
        status, _ = self.request('POST', '/api/review', [f'attacker.invalid:{self.port}'])
        self.assertEqual(status, 403)

    def test_missing_duplicate_or_malformed_host_is_rejected(self):
        invalid = [[], [self.authority, self.authority],
                   [self.authority, f'attacker.invalid:{self.port}'],
                   ['localhost'], [f'localhost:{self.port + 1}'],
                   [f'localhost:0{self.port}'], [self.authority + ' '],
                   [self.authority + '/'], [self.authority + '#x'],
                   ['http://' + self.authority], [f'user@{self.authority}'],
                   [f'127.0.0.1.evil:{self.port}']]
        for hosts in invalid:
            for method, path in (('GET', '/api/sessions'), ('POST', '/api/review')):
                with self.subTest(hosts=hosts, method=method):
                    self.assertEqual(self.request(method, path, hosts)[0], 403)

    def test_get_rejects_foreign_null_empty_or_duplicate_origin(self):
        local = f'http://{self.authority}'
        for origins in (('https://attacker.invalid',), ('null',), ('',),
                        (local, local), (local, 'https://attacker.invalid'),
                        (f'http://localhost:{self.port + 1}',)):
            with self.subTest(origins=origins):
                status, body = self.request('GET', '/api/sessions/' + self.session_id,
                                            origins=origins)
                self.assertEqual(status, 403)
                self.assertNotIn('PRIVATE_BOUNDARY_TEST_ONLY', body)

    def test_post_rejects_foreign_null_empty_or_duplicate_origin(self):
        local = f'http://{self.authority}'
        for origins in (('https://attacker.invalid',), ('null',), ('',),
                        (local, local), (local, 'https://attacker.invalid')):
            with self.subTest(origins=origins):
                self.assertEqual(self.request('POST', '/api/review', origins=origins)[0], 403)

    def test_absolute_target_authority_must_also_be_local(self):
        for method, route in (('GET', '/api/sessions'), ('POST', '/api/review')):
            with self.subTest(method=method):
                self.assertEqual(self.request(method, f'http://{self.authority}{route}')[0], 200)
                self.assertEqual(self.request(method, f'http://attacker.invalid:{self.port}{route}')[0], 403)

    def test_large_refused_upload_returns_json_instead_of_resetting_connection(self):
        cases = [
            ('/api/review', 'application/json', MAX_BODY + 1, 413),
            ('/api/import', 'application/json', MAX_IMPORT_BODY + 257, 413),
            ('/api/review', 'text/plain', MAX_BODY, 415),
            ('/api/missing', 'application/json', MAX_BODY, 404),
        ]
        for path, content_type, size, expected in cases:
            with self.subTest(path=path, content_type=content_type):
                connection = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
                try:
                    connection.request('POST', path, b' ' * size,
                                       {'Content-Type': content_type})
                    response = connection.getresponse()
                    self.assertEqual(response.status, expected)
                    self.assertIn('error', json.loads(response.read()))
                finally:
                    connection.close()

    def test_incomplete_refused_upload_does_not_wait_forever_for_body(self):
        connection = http.client.HTTPConnection('127.0.0.1', self.port, timeout=2)
        try:
            with patch('prototype.server.DISCARD_BODY_TIMEOUT', 0.1):
                connection.putrequest('POST', '/api/review')
                connection.putheader('Content-Type', 'application/json')
                connection.putheader('Content-Length', str(MAX_BODY + 1))
                connection.endheaders()
                response = connection.getresponse()
                self.assertEqual(response.status, 413)
                self.assertIn('error', json.loads(response.read()))
        finally:
            connection.close()


if __name__ == '__main__':
    unittest.main()
