"""Offline checks for the official SDK adapter; never use a real credential."""
import importlib
import importlib.util
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import prototype  # Bootstrap the V2-pinned dependencies before importing SDK modules.


class ModelTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(importlib.util.find_spec('prototype.model_adapter'),
                             'The model adapter has not been implemented')
        self.adapter = importlib.import_module('prototype.model_adapter')
        self.config = {'provider': 'MiniMax', 'protocol': 'anthropic',
                       'base_url': 'https://api.minimaxi.com/anthropic',
                       'model': 'MiniMax-M3.1-Flash-Preview'}

    def response(self, **overrides):
        values = dict(content=[SimpleNamespace(type='thinking', thinking='private reasoning'),
                               SimpleNamespace(type='text', text='safe answer')],
                      model=self.config['model'], usage=SimpleNamespace(input_tokens=23, output_tokens=17),
                      stop_reason='end_turn', id='msg_test', _request_id='request_test')
        values.update(overrides)
        return SimpleNamespace(**values)

    def sdk(self, response=None, error=None):
        client = MagicMock()
        client.messages.create.return_value = response or self.response()
        if error:
            client.messages.create.side_effect = error
        return client

    def test_missing_key_never_constructs_sdk_client(self):
        with patch.object(self.adapter, 'get_api_key', return_value=None), \
                patch.object(self.adapter, 'Anthropic') as factory:
            with self.assertRaises(self.adapter.ModelError) as caught:
                self.adapter.call_model('system', 'user', self.config)
        self.assertEqual(caught.exception.code, 'not_configured')
        factory.assert_not_called()

    def test_failed_request_keeps_only_numeric_status_without_sensitive_details(self):
        error=RuntimeError('credential and response body must never be emitted')
        error.status_code=503
        with patch.object(self.adapter,'Anthropic',return_value=self.sdk(error=error)):
            with self.assertRaises(self.adapter.ModelError) as caught:
                self.adapter.call_model('system','user',self.config,'offline-test-key')
        self.assertEqual(caught.exception.diagnostic,{'kind':'request_failed','http_status':503})
        self.assertNotIn('credential',str(caught.exception))
        self.assertNotIn('response body',json.dumps(caught.exception.diagnostic))

    def test_status_does_not_read_or_expose_key(self):
        with patch.object(self.adapter, 'key_is_configured', return_value=True), \
                patch.object(self.adapter, 'get_api_key', side_effect=AssertionError('must not decrypt')):
            result = self.adapter.model_status()
        self.assertEqual(result['provider'], 'MiniMax')
        self.assertTrue(result['configured'])
        self.assertEqual(set(result), {'configured', 'provider', 'model', 'base_url', 'protocol'})

    def test_official_sdk_parameters_and_only_text_is_retained(self):
        client = self.sdk()
        with patch.object(self.adapter, 'Anthropic', return_value=client) as factory:
            result = self.adapter.call_model('system', 'user', self.config, 'offline-test-key')
        self.assertEqual(result['text'], 'safe answer')
        self.assertNotIn('private reasoning', json.dumps(result))
        self.assertEqual(result['usage'], {'input_tokens': 23, 'output_tokens': 17})
        self.assertEqual(factory.call_args.kwargs['max_retries'], 0)
        self.assertEqual(factory.call_args.kwargs['timeout'], 120)
        transport = factory.call_args.kwargs['http_client']
        self.assertFalse(transport.follow_redirects)
        arguments = client.messages.create.call_args.kwargs
        self.assertEqual(arguments['output_config'], {'effort': 'medium'})
        self.assertGreaterEqual(arguments['max_tokens'], 4096)
        self.assertNotIn('thinking', arguments)
        self.assertNotIn('tools', arguments)

    def test_disallowed_urls_are_rejected_before_credentials(self):
        urls = ['http://example.com/anthropic', 'https://user:password@example.com',
                'https://api.minimaxi.com/anthropic?token=hidden',
                'https://api.minimaxi.com/anthropic#fragment', 'file:///secrets',
                'https://api.minimaxi.com\\@evil.test']
        with patch.object(self.adapter, 'get_api_key', side_effect=AssertionError('must not read')):
            for url in urls:
                with self.subTest(url=url), self.assertRaises(self.adapter.ModelError):
                    self.adapter.call_model('s', 'u', {**self.config, 'base_url': url})

    def test_loopback_http_needs_explicit_test_opt_in(self):
        config = {**self.config, 'base_url': 'http://127.0.0.1:12345'}
        with self.assertRaises(self.adapter.ModelError):
            self.adapter.call_model('s', 'u', config, 'offline-test-key')
        with patch.object(self.adapter, 'Anthropic', return_value=self.sdk()):
            result = self.adapter.call_model('s', 'u', {**config, 'allow_localhost_http': True}, 'offline-test-key')
        self.assertEqual(result['text'], 'safe answer')

    def test_network_errors_do_not_disclose_credentials_or_request_body(self):
        secret = 'offline-secret-marker-123'
        client = self.sdk(error=RuntimeError(secret + ' full manuscript should not leak'))
        with patch.object(self.adapter, 'Anthropic', return_value=client):
            with self.assertRaises(self.adapter.ModelError) as caught:
                self.adapter.call_model('s', 'u', self.config, secret)
        self.assertNotIn(secret, str(caught.exception))
        self.assertNotIn('manuscript', str(caught.exception))
        self.assertIsNone(caught.exception.__cause__)
        self.assertTrue(caught.exception.__suppress_context__)

    def test_timeout_is_distinct_and_not_retried(self):
        client = self.sdk(error=TimeoutError('sensitive request text'))
        with patch.object(self.adapter, 'Anthropic', return_value=client):
            with self.assertRaises(self.adapter.ModelError) as caught:
                self.adapter.call_model('s', 'u', self.config, 'offline-test-key')
        self.assertEqual(caught.exception.code, 'timeout')
        self.assertEqual(client.messages.create.call_count, 1)

    def test_truncated_response_is_not_presented_as_success(self):
        with patch.object(self.adapter, 'Anthropic', return_value=self.sdk(self.response(stop_reason='max_tokens'))):
            with self.assertRaises(self.adapter.ModelError) as caught:
                self.adapter.call_model('s', 'u', self.config, 'offline-test-key')
        self.assertEqual(caught.exception.code, 'output_truncated')
        self.assertEqual(caught.exception.usage['output_tokens'], 17)

    def test_secret_in_unexpected_success_text_is_redacted(self):
        client = self.sdk(self.response(content=[SimpleNamespace(type='text', text='key: offline-test-key')]))
        with patch.object(self.adapter, 'Anthropic', return_value=client):
            result = self.adapter.call_model('s', 'u', self.config, 'offline-test-key')
        self.assertNotIn('offline-test-key', json.dumps(result))

    def test_configuration_cannot_embed_secret(self):
        with self.assertRaises(self.adapter.ModelError):
            self.adapter.call_model('s', 'u', {**self.config, 'api_key': 'never-store-this'}, 'offline-test-key')

    def test_redirect_is_not_followed_by_real_sdk(self):
        try:
            import httpx2 as httpx
        except ImportError:
            import httpx
        requests = []

        def handler(request):
            requests.append(request)
            return httpx.Response(302, headers={'location': 'https://other-host.invalid/collect'})

        http_client = self.adapter.DefaultHttpxClient(transport=httpx.MockTransport(handler), follow_redirects=False)
        with patch.object(self.adapter, 'DefaultHttpxClient', return_value=http_client):
            with self.assertRaises(self.adapter.ModelError):
                self.adapter.call_model('s', 'u', self.config, 'offline-test-key')
        self.assertEqual(len(requests), 1)
        self.assertEqual(requests[0].url.host, 'api.minimaxi.com')


class KeyStoreTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(importlib.util.find_spec('prototype.key_store'),
                             'The key store has not been implemented')
        self.store = importlib.import_module('prototype.key_store')

    def test_environment_takes_precedence_without_reading_file(self):
        with patch.dict(os.environ, {'LUNHENG_API_KEY': 'offline-key'}), \
                patch.object(self.store, '_read_dpapi_key', side_effect=AssertionError('must not read')):
            self.assertEqual(self.store.get_api_key(), 'offline-key')

    def test_missing_key_is_reported_without_creating_files(self):
        with patch.dict(os.environ, {'LUNHENG_API_KEY': ''}), \
                patch.object(self.store, '_key_path', return_value=None):
            self.assertIsNone(self.store.get_api_key())
            self.assertFalse(self.store.key_is_configured())

    def test_dpapi_command_captures_plaintext_and_never_logs_it(self):
        from pathlib import Path
        completed = subprocess.CompletedProcess([], 0, 'offline-decrypted-key', '')
        with patch.object(self.store.subprocess, 'run', return_value=completed) as run:
            result = self.store._read_dpapi_key(Path('C:/fake/minimax-v2.key'))
        self.assertEqual(result, 'offline-decrypted-key')
        self.assertTrue(run.call_args.kwargs['capture_output'])
        self.assertFalse(run.call_args.kwargs.get('shell', False))
        self.assertNotIn('offline-decrypted-key', repr(run.call_args))

    def test_dpapi_failure_is_sanitized(self):
        from pathlib import Path
        completed = subprocess.CompletedProcess([], 1, 'offline-secret', 'sensitive diagnostics')
        with patch.object(self.store.subprocess, 'run', return_value=completed):
            with self.assertRaises(self.store.KeyStoreError) as caught:
                self.store._read_dpapi_key(Path('C:/fake/minimax-v2.key'))
        self.assertNotIn('offline-secret', str(caught.exception))
        self.assertNotIn('sensitive', str(caught.exception))

    @unittest.skipUnless(os.name == 'nt', 'DPAPI requires Windows')
    def test_real_windows_dpapi_roundtrip_uses_only_a_temporary_fake_key(self):
        import hashlib
        fake_key = 'lunheng-offline-dpapi-fixture-2026'
        with tempfile.TemporaryDirectory(prefix='lunheng-dpapi-test-') as directory:
            path = Path(directory) / 'fixture.key'
            environment = os.environ.copy()
            environment.update(LUNHENG_TEST_SECRET=fake_key, LUNHENG_TEST_FILE=str(path))
            executable = Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
            environment['PSModulePath'] = str(executable.parent / 'Modules')
            script = (
                "$ErrorActionPreference = 'Stop'; "
                '$secure = ConvertTo-SecureString $env:LUNHENG_TEST_SECRET -AsPlainText -Force; '
                'try { [IO.File]::WriteAllText($env:LUNHENG_TEST_FILE, (ConvertFrom-SecureString $secure)) } '
                'finally { $secure.Dispose() }'
            )
            encrypted = subprocess.run([str(executable), '-NoLogo', '-NoProfile', '-NonInteractive', '-Command', script],
                                       env=environment, capture_output=True, timeout=10,
                                       creationflags=subprocess.CREATE_NO_WINDOW)
            detail = encrypted.stderr.decode('utf-8', errors='replace').replace(fake_key, '[redacted]')
            self.assertEqual(encrypted.returncode, 0, 'Could not create temporary DPAPI fixture: ' + detail)
            actual = self.store._read_dpapi_key(path)
            self.assertEqual(hashlib.sha256(actual.encode()).hexdigest(),
                             hashlib.sha256(fake_key.encode()).hexdigest())


if __name__ == '__main__':
    unittest.main()
