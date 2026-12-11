import json
from pathlib import Path
import tempfile
import unittest

from prototype.desktop_bridge import dispatch


ROOT = Path(__file__).resolve().parents[2]


class NativeSessionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)

    def call(self, op, **args):
        return dispatch(dict(op=op, data_dir=str(self.folder), **args))

    def test_structured_manuscript_uses_its_own_revised_experiment(self):
        initial = self.call('check', path=str(ROOT / 'prototype/data/sample.json'))
        expected = json.loads((ROOT/'prototype/data/sample_revision.json').read_text(encoding='utf-8'))
        revised = self.call('recheck', id=initial['id'], path=str(ROOT/'prototype/data/sample_revision.json'))
        export = self.folder/'structured.json'
        self.call('export', id=revised['id'], path=str(export), format='json')
        bundle = json.loads(export.read_text(encoding='utf-8'))
        self.assertEqual(bundle['reviews'][-1]['input_snapshot']['experiment'], expected['experiment'])
        self.assertEqual(bundle['provenance']['extraction_method'], 'structured-json')
        bad = self.folder/'bad.json'
        bad.write_text('{"manuscript": {}, "experiment": 1}',encoding='utf-8')
        with self.assertRaises(ValueError):
            self.call('check',path=str(bad))

    def test_word_review_history_replay_and_export(self):
        first = self.call('check', path=str(ROOT / 'examples/XNet_初稿.docx'))
        self.assertEqual(first['summary']['confirmed'], 1)
        issue = next(x for x in first['findings'] if x['status'] == 'confirmed')
        self.assertEqual({a['quote'] for a in issue['anchors']}, {'91.4', '92.4'})
        self.assertTrue(any('第 3 行第 2 列' in a['label'] for a in issue['anchors']))
        second = self.call(
            'recheck',
            id=first['id'],
            path=str(ROOT / 'examples/XNet_修订稿.docx'),
            response='按表 1 更正摘要',
        )
        self.assertEqual(second['summary']['resolved'], 1)
        self.assertEqual(second['versions'], 2)
        self.assertTrue(
            any(
                '原稿' in a['label']
                for f in second['findings']
                if f['status'] == 'resolved'
                for a in f['anchors']
            )
        )
        self.assertEqual(self.call('list')['sessions'][0]['id'], second['id'])
        self.assertEqual(self.call('open', id=first['id'])['summary']['confirmed'], 1)
        for fmt in ('json', 'html', 'markdown'):
            target = self.folder / ('记录.' + fmt)
            self.call('export', id=second['id'], format=fmt, path=str(target))
            self.assertTrue(target.stat().st_size)
            with self.assertRaises(ValueError):
                self.call('export', id=second['id'], format=fmt, path=str(target))
        self.assertEqual(
            self.call('report', id=second['id'])['markdown'],
            (self.folder / '记录.markdown').read_text(encoding='utf-8'),
        )
        audit = self.folder / '记录.json'
        restored = self.call('import_audit', path=str(audit))
        self.assertEqual(restored['summary'], second['summary'])
        packet = json.loads(audit.read_text(encoding='utf-8'))
        packet['reviews'][-1]['summary']['confirmed'] = 9
        audit.write_text(json.dumps(packet), encoding='utf-8')
        with self.assertRaises(ValueError):
            self.call('import_audit', path=str(audit))
        self.assertEqual(len(self.call('list')['sessions']), 3)

    def test_revision_preserves_experiment_and_failing_import_does_not_create_a_session(self):
        csv = self.folder / 'predictions.csv'
        csv.write_text('id,split,y_true,y_pred\na,train,,\nb,test,0,0\n', encoding='utf-8')
        first = self.call('check', path=str(ROOT / 'examples/XNet_初稿.docx'), csv=str(csv))
        revised = self.call(
            'recheck', id=first['id'], path=str(ROOT / 'examples/XNet_修订稿.docx'), response='已校对'
        )
        audit = self.folder / '审计.json'
        self.call('export', id=revised['id'], path=str(audit), format='json')
        value = json.loads(audit.read_text(encoding='utf-8'))['reviews'][-1]['input_snapshot']
        self.assertEqual(value['experiment']['test_rows'][0]['id'], 'b')
        csv.write_text('bad', encoding='utf-8')
        with self.assertRaises(ValueError):
            self.call('recheck', id=revised['id'], csv=str(csv), response='修订')
        self.assertEqual(len(self.call('list')['sessions']), 2)
