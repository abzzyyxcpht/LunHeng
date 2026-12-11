import json
import unittest

from prototype.dossier import build_dossier, summarize_session


def payload(version=2, history=None, findings=None):
    review = {
        'version': version,
        'summary': {'confirmed': 1, 'unverified': 0, 'resolved': 1},
        'input_snapshot': {'manuscript': {'title': '真实标题', 'paragraphs': [
            {'id': 'p1', 'text': '正文', 'page': 1, 'source_path': 'main.tex'}]}},
        'findings': findings if findings is not None else [
            {'id': 'F1', 'severity': 'high', 'status': 'confirmed',
             'anchors': [{'kind': 'span', 'ref': 'p1', 'paragraph_id': 'p1'}]},
            {'id': 'F2', 'severity': 'low', 'status': 'resolved',
             'anchors': [{'kind': 'span', 'ref': 'p1', 'paragraph_id': 'p1'}]},
        ],
        'events': [{'hash': 'a' * 64}],
    }
    return {'review': review, 'history': history or [review]}


class DossierTests(unittest.TestCase):
    def test_summary_uses_real_counts(self):
        row = {'id': 's1', 'title': '会话标题', 'version': 2, 'saved_at': '2026-12-08T00:00:00Z',
               'payload': json.dumps(payload(), ensure_ascii=False)}
        data = summarize_session(row)
        self.assertTrue(data['readable'])
        self.assertEqual(data['material_title'], '真实标题')
        self.assertEqual(data['findings_total'], 2)
        self.assertEqual(data['confirmed'], 1)
        self.assertEqual(data['resolved'], 1)
        self.assertEqual(data['high_open'], 1)
        self.assertEqual(data['anchored_coverage'], 1.0)
        self.assertEqual(data['resolution_rate'], 0.5)
        self.assertEqual(data['history_reviews'], 1)
        self.assertEqual(data['chain_head'], 'a' * 64)
        self.assertEqual(data['source_documents'], 1)

    def test_broken_payload_degrades_without_raising(self):
        for bad in ('{not json', {'review': None}, {}, None):
            data = summarize_session({'id': 's2', 'title': '坏会话', 'payload': bad})
            self.assertFalse(data['readable'])
            self.assertEqual(data['id'], 's2')
            self.assertEqual(data['findings_total'], 0)

    def test_attachment_flags_come_from_real_fields(self):
        row = {'id': 's3', 'title': 't', 'payload': json.dumps(
            {**payload(), 'revision': {'x': 1}, 'counterevidence': {'y': 1}, 'expert_panel': {'z': 1}},
            ensure_ascii=False)}
        data = summarize_session(row)
        self.assertTrue(data['has_revision'])
        self.assertTrue(data['has_counterevidence'])
        self.assertTrue(data['has_panel'])

    def test_build_dossier_marks_partial_and_keeps_order(self):
        class Store:
            def recent(self, limit):
                return [{'id': 'a', 'title': 'A', 'payload': None},
                        {'id': 'b', 'title': 'B', 'payload': None}]

        data = build_dossier(Store(), limit=2)
        self.assertEqual([s['id'] for s in data['sessions']], ['a', 'b'])
        self.assertTrue(data['partial'])
        self.assertEqual(data['total'], 2)


if __name__ == '__main__':
    unittest.main()
