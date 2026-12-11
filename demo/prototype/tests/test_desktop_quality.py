import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from prototype.desktop_assistant import respond_local
from prototype.desktop_bridge import dispatch

ROOT = Path(__file__).resolve().parents[2]


class DesktopQualityTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)

    def call(self, op, **args):
        return dispatch({'op': op, 'data_dir': str(self.folder), **args})

    def test_native_bridge_reuses_quality_and_evidence_projections(self):
        session = self.call('check', path=str(ROOT / 'prototype/data/sample.json'))
        insights = self.call('insights', id=session['id'])
        chain = self.call('evidence_chain', id=session['id'])
        self.assertEqual(insights['coverage']['executed_roles'], 5)
        self.assertEqual(len(insights['submission_checklist']), 7)
        self.assertEqual(chain['counts']['deterministic'], 4)
        self.assertTrue(chain['timeline'])

    def test_assistant_reads_the_explicit_session_not_the_latest_one(self):
        first = self.call('check', path=str(ROOT / 'prototype/data/sample.json'))
        second = self.call('recheck', id=first['id'], path=str(ROOT / 'prototype/data/sample_revision.json'), response='已修订')
        settings = {'tools_enabled': True, 'memory_enabled': False}
        latest = respond_local(self.folder, '/摘要', settings)
        bound = respond_local(self.folder, '/摘要', settings, session_id=first['id'])
        self.assertIn('已确认 0 项', latest)
        self.assertIn('已确认 3 项', bound)
        self.assertNotEqual(latest, bound)
        missing = respond_local(self.folder, '/摘要', settings, session_id='not-a-session')
        self.assertIn('找不到指定稿件', missing)

    @unittest.skipUnless(sys.platform == 'win32', '原生 Tk 窗口验收在 Windows 上执行')
    def test_native_quality_window_switches_views_and_returns_to_finding(self):
        result = subprocess.run(
            [sys.executable, '-B', '-X', 'utf8', str(ROOT / 'tools/windows_desktop/verify_quality.py')],
            capture_output=True, text=True, encoding='utf-8', timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertEqual(report['checks'], 9)
        self.assertEqual(report['returned_finding'], 'data.leakage')
        self.assertEqual(report['provider_calls'], 0)


if __name__ == '__main__':
    unittest.main()
