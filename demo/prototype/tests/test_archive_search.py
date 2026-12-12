import json
import tempfile
import unittest
from pathlib import Path

from prototype.archive_search import search_archives
from prototype.engine import review as run_review
from prototype.session_store import SessionStore


class ArchiveSearchTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = SessionStore(Path(self.temp.name) / 'sessions.db')

    def test_cursor_and_bad_payload(self):
        material = json.loads((Path(__file__).resolve().parents[1] / 'data/sample.json').read_text(encoding='utf-8'))
        review = run_review(material)
        session = {'review': review}
        ids = [self.store.save(session) for _ in range(9)]
        with self.store._connect() as db:
            db.execute('UPDATE sessions SET payload=? WHERE id=?', ('{}', ids[-2]))
        query = material['manuscript']['paragraphs'][0]['text'][:10]
        first = search_archives(self.store, {'query': query})
        self.assertEqual((first['checked'], first['unreadable']), (8, 1))
        self.assertEqual(len(first['matches']), 7)
        self.store.save(session)
        last = search_archives(self.store, {'query': query, 'before': first['before']})
        self.assertEqual([item['id'] for item in last['matches']], [ids[0]])
        self.assertIsNone(last['before'])
        self.assertLessEqual(len(json.dumps(first)), 8000)

    def test_invalid_and_empty_requests(self):
        for case in ({}, {'query': True}, {'query': '  '}, {'query': 'x' * 201},
                     {'query': 'x', 'before': False}, {'query': 'x', 'before': -1}, {'query': 'x', 'write': True}):
            with self.subTest(case=case), self.assertRaises(ValueError):
                search_archives(self.store, case)
        self.assertEqual(search_archives(self.store, {'query': 'x'}),
                         {'matches': [], 'checked': 0, 'unreadable': 0, 'before': None})

    def test_restarted_version_and_oversized_legacy_row(self):
        material = json.loads((Path(__file__).resolve().parents[1] / 'data/sample.json').read_text(encoding='utf-8'))
        first = run_review(material)
        material['manuscript']['title'] += ' · 第二次独立核查'
        last = run_review(material)
        sid = self.store.save({'review': last, 'history': [first, last]})
        chain = first['integrity']['chain_head']
        result = search_archives(self.store, {'query': chain})
        self.assertEqual((result['matches'][0]['kind'], result['matches'][0]['key']), ('audit', chain))
        with self.store._connect() as db:
            db.execute('UPDATE sessions SET payload=zeroblob(?) WHERE id=?', (4 * 1024 * 1024 + 1, sid))
        self.assertEqual(search_archives(self.store, {'query': '旧档'})['unreadable'], 1)
