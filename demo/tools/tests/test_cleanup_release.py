"""Exercise cleanup in disposable workspaces, never in the user's project."""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / 'cleanup_release.ps1'
POWERSHELL = shutil.which('pwsh') or shutil.which('powershell')


@unittest.skipUnless(POWERSHELL, 'PowerShell required for Windows cleanup validation')
class CleanupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='lunheng-cleanup-', ignore_cleanup_errors=True)
        self.addCleanup(self.temp.cleanup)
        self.workspace = Path(self.temp.name)
        self.root = self.workspace / 'demo'
        (self.root / 'tools').mkdir(parents=True)
        shutil.copy2(SCRIPT, self.root / 'tools/cleanup_release.ps1')
        self.keep = [
            'prototype/server.py', 'tools/helper.py', 'assets/ui/panel_review.png',
            'assets/ui/workbench_start.png', 'assets/ui/workbench_reviewed.png',
            'assets/ui/demo_completed.png', 'evidence/all_tests.log',
            'evidence/source.json', 'output/report.html', 'output/presentation.pptx',
            '.local/sessions.sqlite3', '.venv/marker.txt', 'submission.zip',
        ]
        self.discard = ['build/render.png', 'build/tooling/ffmpeg.zip', 'logs/test.log',
                        'prototype/__pycache__/server.pyc', 'tools/nested/__pycache__/helper.pyc']
        for name in self.keep + self.discard:
            p = self.root / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(name, encoding='utf-8')
        for name in ['v5/baseline', '_wsenv/marker']:
            p = self.workspace / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(name, encoding='utf-8')

    def run_cleanup(self, *arguments):
        return subprocess.run([POWERSHELL, '-NoProfile', '-ExecutionPolicy', 'Bypass',
                               '-File', str(self.root / 'tools/cleanup_release.ps1'), *arguments],
                              capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=30)

    def test_preview_is_read_only_and_does_not_select_deliverables(self):
        result = self.run_cleanup()
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertFalse(report['applied'])
        targets = [x['path'].replace('\\', '/') for x in report['targets']]
        self.assertFalse(any('/assets/' in p or '/.local/' in p or '/evidence/' in p for p in targets))
        for name in self.keep + self.discard:
            self.assertTrue((self.root / name).exists(), name)

    def test_dev_cleanup_preserves_the_existing_release_record(self):
        record = self.root / 'evidence/release/cleanup_report.json'
        record.parent.mkdir()
        record.write_bytes(b'release record')
        result = self.run_cleanup('-Apply', '-SkipReleaseReport')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(json.loads(result.stdout)['applied'])
        self.assertEqual(record.read_bytes(), b'release record')
        self.assertFalse((self.root / 'build').exists())

    def test_apply_removes_only_generated_work_and_preserves_proof_and_runtime(self):
        result = self.run_cleanup('-Apply')
        self.assertEqual(result.returncode, 0, result.stderr)
        for name in self.keep:
            self.assertEqual((self.root / name).read_text(encoding='utf-8'), name)
        for name in self.discard:
            self.assertFalse((self.root / name).exists(), name)
        self.assertTrue((self.workspace / 'v5/baseline').exists())
        self.assertTrue((self.workspace / '_wsenv/marker').exists())
        report = json.loads((self.root / 'evidence/release/cleanup_report.json').read_text(encoding='utf-8-sig'))
        self.assertTrue(report['applied'])
        self.assertGreater(report['bytes'], 0)

    def test_repeated_apply_is_idempotent(self):
        first = self.run_cleanup('-Apply')
        self.assertEqual(first.returncode, 0, first.stderr)
        second = self.run_cleanup('-Apply')
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(json.loads(second.stdout)['bytes'], 0)

    def test_nested_junction_rejects_whole_plan_before_any_deletion(self):
        outside = self.workspace / 'outside'
        outside.mkdir()
        protected = outside / 'keep.txt'
        protected.write_text('keep', encoding='utf-8')
        link = self.root / 'logs/link'
        command = "New-Item -ItemType Junction -Path '" + str(link).replace("'", "''") + "' -Target '" + str(outside).replace("'", "''") + "' | Out-Null"
        created = subprocess.run([POWERSHELL, '-NoProfile', '-Command', command], capture_output=True)
        self.assertEqual(created.returncode, 0, created.stderr)
        try:
            result = self.run_cleanup('-Apply')
            self.assertNotEqual(result.returncode, 0)
            self.assertTrue((self.root / 'build/render.png').exists())
            self.assertEqual(protected.read_text(), 'keep')
        finally:
            # Unlink the junction itself with PowerShell; never recurse its target.
            subprocess.run([POWERSHELL, '-NoProfile', '-Command',
                            "(Get-Item -LiteralPath '" + str(link).replace("'", "''") + "').Delete()"], check=True, capture_output=True)


if __name__ == '__main__':
    unittest.main()
