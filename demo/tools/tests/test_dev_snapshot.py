"""A developer snapshot keeps dirty source and rejects missing or mismatched inputs."""
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
import zipfile

spec = importlib.util.spec_from_file_location('dev_snapshot', Path(__file__).resolve().parents[1] / 'dev_snapshot.py')
snapshot = importlib.util.module_from_spec(spec)
spec.loader.exec_module(snapshot)


class DevSnapshotTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / '有 空格的工作台'
        for name in sorted(snapshot.REQUIRED | {'examples/paper.json', 'prototype/web/app.js', 'prototype/untracked.py'}):
            self.write(name, b'{}' if name.endswith('.json') else b'initial')
        self.write('prototype/web/index.html', b'<script src="app.js"></script>')

    def write(self, name, data):
        file = self.root / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(data)
        return file

    def test_two_distinct_snapshots_capture_dirty_source_and_detect_later_tampering(self):
        self.write('examples/XNet_初稿.docx', b'word manuscript fixture')
        for name in ('prototype/.mimosa/raw.source', 'prototype/.local/private.json', 'examples/credentials.json',
                     'prototype/tmp-scratch/stale.py', 'prototype/__pycache__/old.py', 'output/report.pdf', '.env'):
            self.write(name, b'private')
        first, count = snapshot.create(self.root)
        self.write('prototype/untracked.py', b'changed after first snapshot')
        second, _ = snapshot.create(self.root)
        self.assertNotEqual(first, second)
        self.assertEqual(count, snapshot.verify(first))
        with zipfile.ZipFile(first) as z:
            self.assertEqual(z.read('prototype/untracked.py'), b'initial')
            self.assertEqual(z.read('examples/XNet_初稿.docx'), b'word manuscript fixture')
            self.assertFalse(any(z.read(i) == b'private' for i in z.namelist()))
        damaged = self.root / 'damaged.zip'
        with zipfile.ZipFile(second) as original, zipfile.ZipFile(damaged, 'x') as out:
            for name in original.namelist():
                out.writestr(name, b'changed' if name == 'prototype/untracked.py' else original.read(name))
        with self.assertRaisesRegex(ValueError, 'SHA-256 mismatch'):
            snapshot.verify(damaged)

    def test_missing_ui_dependency_or_tracked_source_cannot_be_published(self):
        (self.root / 'prototype/web/app.js').unlink()
        with self.assertRaisesRegex(ValueError, 'Missing workbench assets'):
            snapshot.create(self.root)
        self.assertFalse(list((self.root / '.local/recovery').glob('*.zip')))
        if shutil.which('git'):
            self.write('prototype/web/app.js', b'')
            for command in (['init', '-q'], ['add', '--', 'prototype/untracked.py']):
                subprocess.run(['git', '-C', str(self.root), *command], check=True, capture_output=True)
            (self.root / 'prototype/untracked.py').unlink()
            with self.assertRaisesRegex(ValueError, 'Missing source files'):
                snapshot.create(self.root)

    def test_real_source_zip_is_not_dropped_from_inventory(self):
        self.write('prototype/data/real_sources/dev/paper.zip', b'zip-fixture')
        self.assertIn('prototype/data/real_sources/dev/paper.zip', snapshot.inventory(self.root))

    def test_directory_links_are_not_read_or_used_as_destinations(self):
        outside = Path(self.temp.name) / 'outside'
        outside.mkdir()
        (outside / 'private.py').write_bytes(b'private')
        linked = self.root / 'prototype' / 'linked'
        def link(path):
            try:
                path.symlink_to(outside, target_is_directory=True)
            except OSError:
                if os.name != 'nt':
                    raise
                subprocess.run(['cmd', '/d', '/c', 'mklink', '/J', str(path), str(outside)],
                               check=True, capture_output=True)
        link(linked)
        self.assertNotIn('prototype/linked/private.py', snapshot.inventory(self.root))
        link(self.root / '.local')
        with self.assertRaisesRegex(ValueError, 'destination'):
            snapshot.create(self.root)
        self.assertEqual([x.name for x in outside.iterdir()], ['private.py'])


if __name__ == '__main__':
    unittest.main()

