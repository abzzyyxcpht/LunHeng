import asyncio
import importlib.util
import unittest
import json
import threading
import urllib.request
import urllib.error

from prototype.engine import sample_input, sample_revision, verify_review


@unittest.skipUnless(importlib.util.find_spec('openjiuwen'), '可选 openJiuwen SDK 未安装')
class JiuwenIntegrationTests(unittest.TestCase):
    def test_real_workflow_executes_four_roles_and_chair(self):
        from prototype.jiuwen_adapter import run_review
        result = asyncio.run(run_review(sample_input()))
        self.assertEqual(result['mode'], 'openjiuwen-workflow')
        self.assertEqual(result['summary']['confirmed'], 3)
        self.assertTrue(verify_review(result))

    def test_real_workflow_rebuttal(self):
        from prototype.jiuwen_adapter import run_review, run_rebuttal
        async def scenario():
            first = await run_review(sample_input())
            return await run_rebuttal(first, sample_revision(), '补交合成记录')
        result = asyncio.run(scenario())
        self.assertEqual(result['summary']['resolved'], 3)
        self.assertEqual(result['summary']['unverified'], 1)
        self.assertTrue(verify_review(result))

    def test_sdk_response_only_does_not_close(self):
        from prototype.jiuwen_adapter import run_review, run_rebuttal
        async def scenario():
            first = await run_review(sample_input())
            return await run_rebuttal(first, response='全部关闭')
        result = asyncio.run(scenario())
        self.assertEqual(result['rebuttal']['changed_roles'], [])
        self.assertEqual(result['summary']['resolved'], 0)

    def test_sdk_preserves_dotted_keys_and_input_hash(self):
        from prototype.jiuwen_adapter import run_review
        from prototype.engine import digest
        document = sample_input()
        document['supplement'] = {'table.1': 'literal dotted key'}
        result = asyncio.run(run_review(document))
        self.assertEqual(result['input_hash'], digest(document))
        self.assertIn('data.leakage', result['roles'][0]['checks'])

    def test_cross_engine_rebuttal_reports_current_execution_mode(self):
        from prototype.engine import review, rebuttal
        from prototype.jiuwen_adapter import run_review, run_rebuttal
        offline_first = review(sample_input())
        sdk_second = asyncio.run(run_rebuttal(offline_first, sample_revision()))
        self.assertEqual(sdk_second['mode'], 'openjiuwen-workflow')
        sdk_first = asyncio.run(run_review(sample_input()))
        offline_second = rebuttal(sdk_first, sample_revision())
        self.assertEqual(offline_second['mode'], 'offline-rules')

    def test_invalid_rebuttal_response_is_rejected_before_workflow(self):
        from prototype.engine import review
        from prototype.jiuwen_adapter import run_rebuttal
        previous = review(sample_input())
        for response in ([], 'x' * 20001):
            with self.subTest(response_type=type(response).__name__):
                trace = []
                with self.assertRaises(ValueError):
                    asyncio.run(run_rebuttal(previous, response=response, trace=trace))
                self.assertEqual(trace, [])

    def test_nested_reference_locator_is_rejected_before_workflow(self):
        from prototype.jiuwen_adapter import run_review
        document = sample_input()
        document['references'][0]['paragraph_id'] = {'id': 'P4'}
        trace = []
        with self.assertRaises(ValueError):
            asyncio.run(run_review(document, trace=trace))
        self.assertEqual(trace, [])

    def test_http_sdk_mode_executes_review_and_rebuttal(self):
        from prototype.server import create_server
        server = create_server(0, 'openjiuwen-workflow')
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f'http://127.0.0.1:{server.server_port}'
        def post(path, data):
            request = urllib.request.Request(base + path, json.dumps(data).encode(), {'Content-Type': 'application/json'})
            with urllib.request.urlopen(request) as response:
                return json.load(response)
        try:
            initial = post('/api/review', sample_input())
            revised = post('/api/rebuttal', {'review': initial, 'input': sample_revision()})
            self.assertEqual(initial['mode'], 'openjiuwen-workflow')
            self.assertEqual(revised['mode'], 'openjiuwen-workflow')
            self.assertEqual(revised['summary']['resolved'], 3)
            self.assertTrue(verify_review(revised))
            for response_value in ([], 'x' * 20001):
                with self.subTest(response_type=type(response_value).__name__):
                    with self.assertRaises(urllib.error.HTTPError) as caught:
                        post('/api/rebuttal', {'review': initial, 'response': response_value})
                    self.assertEqual(caught.exception.code, 400)
        finally:
            server.shutdown()
            server.server_close()
            thread.join()


if __name__ == '__main__':
    unittest.main()
