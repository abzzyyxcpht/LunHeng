"""A damaged local workflow record must not hide healthy saved runs."""
import json
import tempfile
import unittest
from pathlib import Path

from prototype import engine
from prototype.swarm_worker import SCHEMA, Store, handle


class SwarmStoreTests(unittest.TestCase):
    def test_non_object_record_is_rejected_and_does_not_break_run_list(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = Store(root)
            document = engine.sample_input()
            good_id, bad_id = 'lh_' + 'a' * 32, 'lh_' + 'b' * 32
            store.save({'schema_version': SCHEMA, 'run_id': good_id,
                        'status': 'running', 'created_at': '2026-10-24T00:00:00+00:00',
                        'document': document, 'document_hash': engine.digest(document)})
            damaged = root / bad_id / 'state.json'
            damaged.parent.mkdir()
            for value in (None, False, 12, 'damaged', []):
                with self.subTest(value=value):
                    damaged.write_text(json.dumps(value), encoding='utf-8')
                    with self.assertRaisesRegex(ValueError, '完整性'):
                        store.load(bad_id)
                    self.assertEqual([run['run_id'] for run in handle({'operation': 'list'}, root)],
                                     [good_id])

    def test_excessively_nested_record_does_not_break_run_list(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = Store(root)
            document = engine.sample_input()
            good_id, bad_id = 'lh_' + 'a' * 32, 'lh_' + 'b' * 32
            store.save({'schema_version': SCHEMA, 'run_id': good_id,
                        'status': 'running', 'created_at': '2026-10-24T00:00:00+00:00',
                        'document': document, 'document_hash': engine.digest(document)})
            damaged = root / bad_id / 'state.json'
            damaged.parent.mkdir()
            damaged.write_text('[' * 20000 + 'null' + ']' * 20000, encoding='utf-8')
            with self.assertRaisesRegex(ValueError, '完整性'):
                store.load(bad_id)
            self.assertEqual([run['run_id'] for run in handle({'operation': 'list'}, root)],
                             [good_id])


if __name__ == '__main__':
    unittest.main()
