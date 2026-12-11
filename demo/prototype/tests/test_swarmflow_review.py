"""Fast IPC boundary tests; native SDK integration is test_swarmflow_runtime."""
import ast
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from prototype.jiuwen_swarm import SWARMFLOW_SOURCE, WorkSwarmRunner, _request, runtime_status, _probe


class WorkSwarmBoundaryTests(unittest.TestCase):
    def test_refresh_discards_previous_unavailable_probe(self):
        _probe.cache_clear()
        with tempfile.TemporaryDirectory() as folder:
            interpreter = Path(folder) / 'python.exe'
            with patch('prototype.jiuwen_swarm._request', side_effect=[RuntimeError('not yet installed'), {'available': True}] ) as request:
                self.assertFalse(runtime_status(interpreter)['available'])
                self.assertFalse(runtime_status(interpreter)['available'])
                self.assertEqual(request.call_count, 1)
                self.assertTrue(runtime_status(interpreter, refresh=True)['available'])
                self.assertEqual(request.call_count, 2)
        _probe.cache_clear()

    def test_workflow_is_async_and_imports_real_facade(self):
        tree = ast.parse(SWARMFLOW_SOURCE.read_text(encoding='utf-8'))
        self.assertTrue(any(isinstance(n, ast.AsyncFunctionDef) and n.name == 'run' for n in tree.body))
        imports = [n for n in tree.body if isinstance(n, ast.ImportFrom) and n.module == 'swarmflow']
        self.assertEqual(len(imports), 1)
        names = {n.name for n in imports[0].names}
        self.assertIn('map_parallel', names)
        self.assertIn('human', names)
        self.assertNotIn('agent', names)

    def test_missing_interpreter_is_explicit(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaisesRegex(RuntimeError, '运行环境'):
                WorkSwarmRunner(python_executable=Path(folder) / 'missing.exe').start({})

    def test_sdk_stderr_is_not_exposed_on_failure(self):
        with tempfile.TemporaryDirectory() as folder:
            interpreter = Path(folder) / 'python.exe'
            interpreter.touch()
            with patch('prototype.jiuwen_swarm.subprocess.run', return_value=SimpleNamespace(stdout='bad json', stderr='private-text')):
                with self.assertRaises(RuntimeError) as caught:
                    _request({'operation': 'status'}, Path(folder), interpreter)
            self.assertNotIn('private-text', str(caught.exception))

    def test_worker_receives_no_model_key_and_no_visible_window(self):
        with tempfile.TemporaryDirectory() as folder:
            interpreter = Path(folder) / 'python.exe'
            interpreter.touch()
            packet = json.dumps({'ok': True, 'result': {'available': True}})
            with patch.dict('os.environ', {'LUNHENG_API_KEY': 'test-only'}):
                with patch('prototype.jiuwen_swarm.subprocess.run', return_value=SimpleNamespace(stdout=packet)) as called:
                    _request({'operation': 'status'}, Path(folder), interpreter)
            self.assertNotIn('LUNHENG_API_KEY', called.call_args.kwargs['env'])
            self.assertTrue(called.call_args.kwargs['capture_output'])


if __name__ == '__main__':
    unittest.main()
