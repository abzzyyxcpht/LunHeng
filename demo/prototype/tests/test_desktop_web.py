"""Native desktop service readiness, independent stdin, and parent lifetime."""
import os
from pathlib import Path
from queue import Queue
import subprocess
import sys
import tempfile
from threading import Thread
import time
import unittest
from urllib.request import ProxyHandler, build_opener


class DesktopWebTests(unittest.TestCase):
    def test_sdk_can_read_stdin_while_parent_owns_live_loopback_service(self):
        source = Path(__file__).resolve().parents[2]
        script = '''
import sys, time
from pathlib import Path
from threading import Thread
from prototype.desktop_web import serve
profile = Path(sys.argv[1])
def check_sdk_stdin():
    while not (profile / "probe").exists():
        time.sleep(.02)
    if sys.stdin.buffer.read(1) == b"":
        (profile / "independent").touch()
Thread(target=check_sdk_stdin, daemon=True).start()
serve(profile)
'''
        with tempfile.TemporaryDirectory() as folder:
            profile = Path(folder)
            proc = subprocess.Popen([sys.executable, '-B', '-c', script, folder], cwd=source,
                                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                    env={**os.environ, 'LOCALAPPDATA': folder})
            try:
                ready = Queue()
                Thread(target=lambda: ready.put(proc.stdout.readline()), daemon=True).start()
                port = int(ready.get(timeout=15))
                self.assertTrue(0 < port <= 65535)
                url = f'http://127.0.0.1:{port}/api/health'
                with build_opener(ProxyHandler({})).open(url, timeout=5) as response:
                    self.assertEqual(response.status, 200)
                (profile / 'probe').touch()
                deadline = time.monotonic() + 5
                while not (profile / 'independent').is_file() and time.monotonic() < deadline:
                    time.sleep(.025)
                self.assertTrue((profile / 'independent').is_file(), 'SDK stdin blocked on desktop lifetime pipe')
                self.assertIsNone(proc.poll())
                proc.stdin.close()
                self.assertEqual(proc.wait(timeout=8), 0)
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    proc.wait(timeout=8)
                proc.stdin.close()
                proc.stdout.close()
                proc.stderr.close()
