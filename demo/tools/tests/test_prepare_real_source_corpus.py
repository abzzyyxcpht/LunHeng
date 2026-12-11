"""真实论文源包规范化与合成探针副本的契约。"""
import gzip
import hashlib
import io
import tarfile
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from prototype import engine
from prototype.ingest import ingest_document
from tools.prepare_real_source_corpus import inject_probe, normalize_source, prepare_corpus


MAIN = '\\documentclass{article}\n\\begin{document}\nReal source text.\n\\end{document}\n'


def tar_source(files):
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode='w:gz') as bundle:
        for name, text in files.items():
            data = text.encode()
            info = tarfile.TarInfo(name)
            info.size = len(data)
            bundle.addfile(info, io.BytesIO(data))
    return stream.getvalue()


class CorpusPreparationTests(unittest.TestCase):
    def test_direct_script_entry_has_project_on_path(self):
        script = Path(__file__).resolve().parents[1] / 'prepare_real_source_corpus.py'
        result = subprocess.run([sys.executable, str(script), '--help'], capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr.decode('utf-8', 'replace'))

    def test_arxiv_tar_becomes_a_safe_readable_zip(self):
        normalized = normalize_source(tar_source({'main.tex': MAIN, 'sections/a.tex': 'Section A.\n'}))
        with ZipFile(io.BytesIO(normalized)) as bundle:
            self.assertEqual(set(bundle.namelist()), {'main.tex', 'sections/a.tex'})
        result = ingest_document('paper.zip', normalized)
        self.assertEqual(result['document']['manuscript']['paragraphs'][0]['text'], 'Real source text.')

    def test_tar_path_escape_is_rejected(self):
        with self.assertRaises(ValueError):
            normalize_source(tar_source({'../escape.tex': MAIN}))

    def test_prepare_corpus_writes_hashes_and_never_overwrites(self):
        record = {
            'id': 'fixture', 'cohort': 'dev', 'arxiv': '0000.00000v1', 'title': 'Fixture Paper',
            'authors': ['A. Author'], 'license': 'CC BY 4.0',
            'license_url': 'https://creativecommons.org/licenses/by/4.0/',
        }
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            target = Path(folder) / 'corpus'
            manifest = prepare_corpus(target, records=[record],
                                      downloader=lambda _: tar_source({'main.tex': MAIN}))
            self.assertEqual(manifest['papers'][0]['original'], 'dev/fixture/original.zip')
            self.assertEqual(manifest['papers'][0]['mutation']['to'], '91.4')
            self.assertTrue((target / 'ATTRIBUTION.md').is_file())
            self.assertEqual(len(manifest['papers'][0]['sha256']['original']), 64)
            with self.assertRaises(FileExistsError):
                prepare_corpus(target, records=[record],
                               downloader=lambda _: tar_source({'main.tex': MAIN}))

    def test_resume_reuses_verified_original_without_downloading(self):
        record = {
            'id': 'fixture', 'cohort': 'dev', 'arxiv': '0000.00000v1', 'title': 'Fixture Paper',
            'authors': ['A. Author'], 'license': 'CC BY 4.0',
            'license_url': 'https://creativecommons.org/licenses/by/4.0/',
        }
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            target = Path(folder) / 'corpus'
            original_path = target / 'dev/fixture/original.zip'
            original_path.parent.mkdir(parents=True)
            original_path.write_bytes(normalize_source(tar_source({'main.tex': MAIN})))
            manifest = prepare_corpus(target, records=[record], resume=True,
                                      downloader=lambda _: self.fail('已有原版不应重新下载'))
            self.assertTrue((target / 'dev/fixture/mutated.zip').is_file())
            self.assertEqual(manifest['papers'][0]['sha256']['original'],
                             hashlib.sha256(original_path.read_bytes()).hexdigest())

    def test_tar_declared_size_is_bounded_before_member_read(self):
        stream = io.BytesIO()
        raw = bytearray(gzip.decompress(tar_source({'main.tex': MAIN, 'huge.tex': 'x'})))
        header = raw.find(b'huge.tex')
        self.assertGreaterEqual(header, 0)
        raw[header + 124:header + 136] = f'{64 * 1024 * 1024 + 1:011o}\0'.encode()
        raw[header + 148:header + 156] = b'        '
        checksum = sum(raw[header:header + 512])
        raw[header + 148:header + 156] = f'{checksum:06o}\0 '.encode()
        with self.assertRaises(ValueError):
            normalize_source(bytes(raw))

    def test_probe_creates_defect_and_repair_without_changing_original(self):
        original = normalize_source(tar_source({'main.tex': MAIN}))
        defective = inject_probe(original, defective=True)
        repaired = inject_probe(original, defective=False)
        original_review = engine.review(ingest_document('original.zip', original)['document'])
        defect_review = engine.review(ingest_document('defect.zip', defective)['document'])
        repaired_review = engine.review(ingest_document('repaired.zip', repaired)['document'])
        target = 'ledger.table_conflict.accuracy.test.auditprobe'
        self.assertFalse(any(item['id'] == target for item in original_review['findings']))
        self.assertTrue(any(item['id'] == target and item['status'] == 'confirmed'
                            for item in defect_review['findings']))
        self.assertFalse(any(item['id'] == target and item['status'] == 'confirmed'
                             for item in repaired_review['findings']))
        closed = engine.rebuttal(defect_review, ingest_document('repaired.zip', repaired)['document'], '修复探针。')
        self.assertIn(target, closed['rebuttal']['closed_ids'])


if __name__ == '__main__':
    unittest.main()
