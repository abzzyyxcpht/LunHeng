import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from prototype.jobs import JobManager


class JobTests(unittest.TestCase):
    def test_completes_and_returns_copy(self):
        manager = JobManager()
        job = manager.submit(lambda: {'ok': True})
        for _ in range(100):
            record = manager.get(job['job_id'])
            if record['state'] == 'completed':
                break
            time.sleep(.005)
        self.assertEqual(record['result'], {'ok': True})
        record['result']['ok'] = False
        self.assertTrue(manager.get(job['job_id'])['result']['ok'])

    def test_rejects_additional_work_when_busy(self):
        event = threading.Event()
        manager = JobManager(capacity=1)
        manager.submit(lambda: event.wait(2))
        try:
            with self.assertRaises(ValueError):
                manager.submit(lambda: {})
        finally:
            event.set()

    def test_secret_error_is_not_exposed(self):
        def fails():
            raise RuntimeError('sensitive-request-body-and-token')
        manager = JobManager()
        job = manager.submit(fails)
        for _ in range(100):
            record = manager.get(job['job_id'])
            if record['state'] == 'failed':
                break
            time.sleep(.005)
        self.assertEqual(record['state'], 'failed')
        self.assertNotIn('sensitive', str(record))

    def test_failed_job_preserves_safe_usage(self):
        class TruncatedError(Exception):
            code = 'output_truncated'
            usage = {'input_tokens': 30, 'output_tokens': 10, 'private_debug': 'hidden'}
            elapsed_ms = 1500
        def fails():
            raise TruncatedError()
        manager = JobManager()
        job = manager.submit(fails)
        for _ in range(100):
            record = manager.get(job['job_id'])
            if record['state'] == 'failed':
                break
            time.sleep(.005)
        self.assertEqual(record['usage'], {'input_tokens': 30, 'output_tokens': 10})
        self.assertEqual(record['elapsed_ms'], 1500)

    def test_restart_marks_unfinished_job_interrupted_without_claiming_resume(self):
        event = threading.Event()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'jobs.json'
            manager = JobManager(state_path=path)
            job = manager.submit(lambda: event.wait(2))
            restarted = JobManager(state_path=path)
            record = restarted.get(job['job_id'])
            self.assertEqual(record['state'], 'interrupted')
            self.assertIn('重新发起', record['error'])
            self.assertNotIn('result', record)
            event.set()
            for _ in range(100):
                if manager.get(job['job_id'])['state'] == 'completed':
                    break
                time.sleep(.005)

    def test_persistent_metadata_never_contains_job_result_or_arguments(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'jobs.json'
            manager = JobManager(state_path=path)
            job = manager.submit(lambda: {'private_result': 'must-not-persist'})
            for _ in range(100):
                if manager.get(job['job_id'])['state'] == 'completed':
                    break
                time.sleep(.005)
            stored = path.read_text(encoding='utf-8')
            self.assertNotIn('must-not-persist', stored)
            self.assertEqual(json.loads(stored)['jobs'][0]['state'], 'completed')

    def test_persistence_failure_is_explicitly_not_resumable(self):
        with tempfile.TemporaryDirectory() as folder:
            manager = JobManager(state_path=Path(folder))
            job = manager.submit(lambda: {'ok': True})
            for _ in range(100):
                record = manager.get(job['job_id'])
                if record['state'] == 'completed':
                    break
                time.sleep(.005)
            self.assertEqual(record['recovery'], 'unavailable')


if __name__ == '__main__':
    unittest.main()
