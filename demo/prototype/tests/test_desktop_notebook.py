from pathlib import Path
import tempfile
import unittest

from prototype.desktop_bridge import dispatch
from prototype.desktop_notebook import Notebook, append_evidence, can_clip, markdown


class EvidenceNotebookTests(unittest.TestCase):
    def test_clips_survive_revision_removal_and_reopen(self):
        examples = Path(__file__).resolve().parents[2] / 'examples'
        with tempfile.TemporaryDirectory() as d:

            def run(op, **options):
                return dispatch(dict(op=op, data_dir=d, **options))

            doc = run('check', path=str(examples / 'XNet_初稿.docx'))
            finding = next(f for f in doc['findings'] if f['status'] == 'confirmed')
            book = Notebook(d)
            ident = book.save(doc['id'], finding['id'], 0)
            self.assertEqual(ident, book.save(doc['id'], finding['id'], 0))
            snapshot = book.items()[0]
            self.assertEqual(snapshot['anchor']['quote'], '91.4')
            self.assertIn('第 3 行第 2 列', snapshot['anchor']['label'])
            self.assertEqual({p['quote'] for p in snapshot['comparison']}, {'91.4', '92.4'})
            run('recheck', id=doc['id'], path=str(examples / 'XNet_修订稿.docx'), response='已核对')
            run('delete', id=doc['id'])
            reopened = Notebook(d)
            self.assertEqual(reopened.items(), [snapshot])
            self.assertIn('XNet', markdown([snapshot]))
            self.assertTrue(append_evidence('我的回应', [snapshot]).startswith('我的回应\n\n'))
            reopened.remove([ident])
            self.assertEqual(reopened.items(), [])

    def test_empty_fields_cannot_be_saved(self):
        for anchor in ({}, {'label': '清单', 'context': '[]'}, {'quote': '', 'context': '  '}):
            self.assertFalse(can_clip(anchor))
