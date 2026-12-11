import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import urlopen

from prototype.readiness import missing_assets
from prototype.server import create_server


class WorkbenchReadinessTests(unittest.TestCase):
    def test_missing_declared_script_prevents_start_and_invalidates_a_running_server(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            web = root / 'web'
            web.mkdir()
            data = root / 'data'
            data.mkdir()
            for name in ('sample.json', 'sample_revision.json'):
                (data / name).write_text('{}')
            (web / 'index.html').write_text('<main id="workspace"></main><script src="app.js?v=2"></script>')
            with patch('prototype.server.WEB', web):
                with self.assertRaisesRegex(ValueError, 'app.js'):
                    create_server(0, db_path=root / 'state.sqlite3')
                script = web / 'app.js'
                script.write_text('"use strict";')
                server = create_server(0, db_path=root / 'state.sqlite3')
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    url = f'http://127.0.0.1:{server.server_port}/api/health'
                    with urlopen(url, timeout=5) as response:
                        self.assertTrue(json.load(response)['ok'])
                    script.unlink()
                    with self.assertRaises(HTTPError) as failed:
                        urlopen(url, timeout=5)
                    with failed.exception as response:
                        self.assertEqual(response.code, 503)
                        payload = json.load(response)
                    self.assertFalse(payload['ok'])
                    self.assertEqual(payload['missing'], ['web/app.js'])
                    (web / 'index.html').unlink()
                    self.assertIn('web/index.html', missing_assets(web))
                finally:
                    server.shutdown()
                    thread.join(timeout=5)
                    server.server_close()
