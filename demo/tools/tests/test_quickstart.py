"""Exercise the delivered first-run path without any site-packages installed."""
import json
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen, Request

ROOT = Path(__file__).resolve().parents[2]


class QuickstartTests(unittest.TestCase):
    def start(self, port=0):
        self.assertTrue((ROOT / 'quickstart.py').is_file(), 'Missing standard-library quickstart entry')
        folder = tempfile.TemporaryDirectory(prefix='lunheng-first-run-', ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        process = subprocess.Popen(
            [sys.executable, '-S', '-B', '-X', 'utf8', str(ROOT / 'quickstart.py'),
             '--no-browser', '--port', str(port), '--data-dir', folder.name],
            cwd=folder.name, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, encoding='utf-8')
        def stop():
            process.terminate()
            process.communicate(timeout=15)
        self.addCleanup(stop)
        import concurrent.futures
        # A bounded readiness wait also catches import/startup failures.
        with concurrent.futures.ThreadPoolExecutor() as pool:
            line = pool.submit(process.stdout.readline).result(timeout=20)
        self.assertTrue(line.startswith('http://127.0.0.1:'), line)
        return line.strip()

    def request(self, url, path, data=None):
        body = None if data is None else json.dumps(data).encode()
        with urlopen(Request(url + path, data=body, headers={'Content-Type':'application/json'}), timeout=20) as response:
            return json.load(response)

    def test_dependency_free_author_loop_and_report(self):
        url = self.start()
        sample = self.request(url, '/api/sample')
        review = self.request(url, '/api/review', sample)
        self.assertGreater(review['summary']['confirmed'], 0)
        explained = self.request(url, '/api/rebuttal', {'review':review, 'response':'仅解释，尚未修改材料'})
        self.assertEqual(explained['summary']['confirmed'], review['summary']['confirmed'])
        revision = self.request(url, '/api/sample-revision')
        revised = self.request(url, '/api/rebuttal', {'review':review, 'input':revision, 'response':'修正数值和数据划分'})
        self.assertEqual(revised['summary']['confirmed'], 0)
        self.assertGreater(revised['summary']['unverified'], 0)
        self.assertGreater(revised['summary']['resolved'], 0)
        report = self.request(url, '/api/report',
                              {'session': {'review': revised, 'history': [review, revised]}})
        self.assertIn('html', report)
        self.assertIn('修正数值和数据划分', report['html'])

    def test_occupied_requested_port_selects_free_loopback_port(self):
        with socket.socket() as occupied:
            occupied.bind(('127.0.0.1', 0))
            occupied.listen()
            port = occupied.getsockname()[1]
            url = self.start(port)
            self.assertNotEqual(int(url.rsplit(':', 1)[1]), port)
            self.assertIsInstance(self.request(url, '/api/sample'), dict)

    def test_invalid_port_fails_with_actionable_error(self):
        self.assertTrue((ROOT / 'quickstart.py').is_file())
        result = subprocess.run([sys.executable, '-S', '-B', str(ROOT / 'quickstart.py'),
                                 '--no-browser', '--port', '65536'], capture_output=True, text=True, timeout=20)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('0..65535', result.stderr)


if __name__ == '__main__':
    unittest.main()
