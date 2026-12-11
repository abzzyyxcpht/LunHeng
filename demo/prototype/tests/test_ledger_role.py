"""The ledger as a review role: its tickets join the review, close on a real fix, and old packages still work."""
import copy
import unittest

from prototype.engine import (ROLE_NAMES, SCHEMA_VERSION, rebuttal, restore_review, review, sample_input,
                              sample_revision, seal, summary, verify_review)
from prototype.report_export import build_author_report

IDENT = 'ledger.metric_conflict.accuracy.test'
BROKEN = 'On the test set, our model reaches an accuracy of 95.0%; the accuracy on the test set is 93.4%.'


def document(text=BROKEN, experiment=None):
    return {'manuscript': {'title': '数值一致性接入测试', 'claim_scope': 'local',
                           'paragraphs': [{'id': 'P1', 'text': text}]},
            'experiment': {} if experiment is None else experiment}


def tickets(result, role='ledger'):
    return [f for f in result['findings'] if f['role'] == role]


class LedgerRoleTests(unittest.TestCase):
    def test_two_counts_assigned_to_different_splits_are_not_a_training_conflict(self):
        from prototype.engine import assemble_review
        from prototype.ledger_rules import audit_ledger
        doc = document('我们将 6 条记录作为训练集，另取 4 条记录作为独立测试集。')
        fresh = review(doc)
        old_roles = [audit_ledger(doc, legacy_split_binding=True) if role['id'] == 'ledger' else role
                     for role in fresh['roles']]
        old = assemble_review(doc, old_roles)
        ident = 'ledger.count_conflict.sample.train'
        self.assertIn(ident, [f['id'] for f in old['findings']])
        self.assertNotIn(ident, [f['id'] for f in fresh['findings']])
        self.assertEqual(restore_review(old, fresh), old)
        for version in (old, fresh):
            same = rebuttal(version, doc)
            self.assertEqual(same['roles'], version['roles'])
            self.assertEqual(same['findings'], version['findings'])
            self.assertEqual(same['rebuttal']['closed_ids'], [])
    def test_a_numeric_conflict_joins_the_review(self):
        result = review(document())
        self.assertEqual((result['schema_version'], [role['id'] for role in result['roles']]), (SCHEMA_VERSION, list(ROLE_NAMES)))
        ticket = tickets(result)[0]
        self.assertEqual((ticket['id'], ticket['status']), (IDENT, 'confirmed'))
        self.assertEqual(result['summary']['confirmed'], 1)
        self.assertEqual([a['ref'] for a in ticket['anchors']], ['P1', 'P1'])
        self.assertTrue(verify_review(result))

    def test_a_real_fix_closes_the_ticket(self):
        first = review(document())
        fixed = rebuttal(first, document(BROKEN.replace('93.4%', '95.0%')), '已把第二处改成与第一处一致的数值。')
        self.assertEqual(fixed['rebuttal']['closed_ids'], [IDENT])
        # Paragraph text also feeds the citation role, so it is recomputed as well; the split and
        # scope roles read nothing that changed.
        self.assertEqual(fixed['rebuttal']['changed_roles'], ['references', 'ledger'])
        self.assertEqual(tickets(fixed)[0]['status'], 'resolved')
        self.assertEqual(fixed['summary']['confirmed'], 0)

    def test_a_new_mistake_keeps_one_ticket(self):
        first = review(document())
        again = rebuttal(first, document(BROKEN.replace('93.4%', '90.0%')), '改过了，但改成了另一个数。')
        self.assertEqual([(f['id'], f['status']) for f in tickets(again)], [(IDENT, 'confirmed')])
        self.assertEqual(again['rebuttal']['closed_ids'], [])
        self.assertEqual(len(again['findings']), len(first['findings']))
        self.assertIn('90.0%', tickets(again)[0]['detail'])

    def test_deleting_the_sentence_does_not_close_the_ticket(self):
        first = review(document())
        removed = rebuttal(first, document('On the test set, our model reaches an accuracy of 95.0%.'), '把那句删掉了。')
        self.assertEqual(tickets(removed)[0]['status'], 'confirmed')
        self.assertEqual(removed['rebuttal']['closed_ids'], [])
        self.assertIn('本轮未提供足以关闭此历史工单的证据', tickets(removed)[0]['detail'])

    def test_the_ledger_is_recomputed_only_when_its_input_changes(self):
        first = review(document())
        ledger = lambda result: next(role for role in result['roles'] if role['id'] == 'ledger')
        elsewhere = copy.deepcopy(first['input_snapshot'])
        elsewhere['references'] = [{'id': 'R1', 'paragraph_id': 'P1', 'title': 'A reference', 'doi': '10.1/abc'}]
        same = rebuttal(first, elsewhere, '补了一条参考文献。')
        self.assertEqual(same['rebuttal']['changed_roles'], ['references'])
        self.assertEqual(ledger(same), ledger(first))
        touched = rebuttal(first, document(BROKEN + ' We used 3 seeds.', experiment={'sites': ['local']}), '补了一句。')
        self.assertIn('ledger', touched['rebuttal']['changed_roles'])
        self.assertNotEqual(ledger(touched)['ledger_hash'], ledger(first)['ledger_hash'])

    def test_the_bundled_sample_keeps_its_tickets(self):
        result = review(sample_input())
        self.assertEqual((result['summary']['confirmed'], result['summary']['unverified']), (3, 1))
        self.assertEqual(tickets(result), [])
        revised = rebuttal(result, sample_revision(), '修正拆分清单与报告准确率。')
        self.assertEqual(len(revised['rebuttal']['closed_ids']), 3)
        self.assertTrue(verify_review(revised))

    def test_reviews_sealed_with_four_roles_still_verify_and_upgrade(self):
        current = review(document())
        legacy = {key: value for key, value in current.items() if key not in ('events', 'integrity')}
        legacy.update(schema_version='1.0', roles=[role for role in legacy['roles'] if role['id'] != 'ledger'])
        legacy['findings'] = [f for f in legacy['findings'] if f['role'] != 'ledger']
        legacy['summary'] = summary(legacy['findings'])
        legacy = seal(legacy)
        self.assertTrue(verify_review(legacy))
        five_as_legacy = seal({**copy.deepcopy(current), 'schema_version': '1.0'})
        four_as_current = seal({**copy.deepcopy(legacy), 'schema_version': SCHEMA_VERSION})
        self.assertFalse(verify_review(five_as_legacy))
        self.assertFalse(verify_review(four_as_current))
        upgraded = rebuttal(legacy, response='在旧版审计包上继续复核。')
        self.assertEqual((upgraded['schema_version'], len(upgraded['roles'])), (SCHEMA_VERSION, len(ROLE_NAMES)))
        self.assertEqual([f['id'] for f in tickets(upgraded)], [IDENT])
        self.assertTrue(verify_review(upgraded))

    def test_a_paused_run_survives_the_upgrade_unless_its_rules_changed(self):
        legacy_input = document('Test accuracy is 95.0%.')
        stored = review(legacy_input)
        self.assertEqual(restore_review(stored, review(legacy_input)), stored)
        with self.assertRaisesRegex(ValueError, '不一致'):
            restore_review(stored, review(document()))
        sealed_with_four = {key: value for key, value in stored.items() if key not in ('events', 'integrity')}
        sealed_with_four.update(schema_version='1.0', roles=stored['roles'][:4])
        sealed_with_four = seal(sealed_with_four)
        self.assertEqual(restore_review(sealed_with_four, review(legacy_input)), sealed_with_four)
        tampered = copy.deepcopy(sealed_with_four)
        tampered['roles'][0]['checks']['data.leakage'] = 'clear'
        with self.assertRaises(ValueError):
            restore_review(seal(tampered), review(legacy_input))

    def test_author_report_points_to_the_sentence(self):
        anchor = tickets(review(document()))[0]['anchors'][0]
        report = build_author_report({'review': review(document())})
        location = f"段落 P1 · 字符 [{anchor['start']}, {anchor['end']})"
        for text in (report['html'], report['markdown']):
            self.assertIn('同一指标的两处数值对不上', text)
            self.assertIn('On the test set, our model reaches an accuracy of', text)
        # Markdown escapes the underscore and the brackets; the id and offsets are intact in the HTML.
        self.assertIn(f'工单：{IDENT}', report['html'])
        self.assertIn(location, report['html'])

    def test_a_manuscript_without_paragraphs_is_accepted(self):
        result = review({'manuscript': {}, 'experiment': {}})
        ledger = next(role for role in result['roles'] if role['id'] == 'ledger')
        self.assertEqual((ledger['findings'], ledger['checks']), ([], {}))
        self.assertTrue(verify_review(result))


if __name__ == '__main__':
    unittest.main()
