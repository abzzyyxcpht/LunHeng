"""Deterministic facts and percentage precision; no model or network access."""
import copy
import importlib
import importlib.util
import unittest

from prototype import engine


def twelve_rows():
    doc = engine.sample_input()
    doc['experiment'].update(test_rows=[
        {'id': f'row-{i}', 'y_true': i % 2, 'y_pred': i % 2 if i < 8 else 1 - i % 2}
        for i in range(12)], train_ids=['row-2', 'other'], reported_accuracy=0.6667)
    return doc


class ComputedFactsTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(importlib.util.find_spec('prototype.computed_facts'), 'Missing deterministic facts node')
        self.module = importlib.import_module('prototype.computed_facts')
        self.doc = twelve_rows()

    def test_eight_of_twelve_exact_counts_and_hash_bound_sources(self):
        before = copy.deepcopy(self.doc)
        result = self.module.compute_facts(self.doc)
        facts = {fact['id']: fact for fact in result['facts']}
        accuracy = facts['accuracy']
        self.assertEqual((accuracy['correct_count'], accuracy['total_count'], accuracy['exact_fraction']), (8, 12, '8/12'))
        self.assertEqual(accuracy['ratio'], 8 / 12)
        self.assertEqual(accuracy['percent'], 100 * 8 / 12)
        self.assertEqual(accuracy['evidence']['rows_hash'], engine.digest(self.doc['experiment']['test_rows']))
        self.assertEqual(result['input_hash'], engine.digest(self.doc))
        self.assertEqual(result['facts_hash'], engine.digest({k: v for k, v in result.items() if k != 'facts_hash'}))
        self.assertEqual(result, self.module.compute_facts(self.doc))
        self.assertEqual(self.doc, before)
        self.doc['experiment']['test_rows'][0]['y_pred'] = 1
        changed = self.module.compute_facts(self.doc)
        self.assertNotEqual(changed['facts_hash'], result['facts_hash'])
        self.assertEqual([f['id'] for f in result['facts']], [f['id'] for f in changed['facts']])

    def test_label_specific_recall_and_overlap_are_not_accuracy(self):
        self.doc['experiment']['test_rows'][10]['y_pred'] = 0
        facts = {f['id']: f for f in self.module.compute_facts(self.doc)['facts']}
        zero, one = facts['confusion.label.0'], facts['confusion.label.1']
        self.assertEqual((zero['true_positive'], zero['false_negative'], zero['recall']['exact_fraction']), (5, 1, '5/6'))
        self.assertEqual((one['true_positive'], one['false_negative'], one['recall']['exact_fraction']), (4, 2, '4/6'))
        self.assertEqual((zero['false_positive'], zero['true_negative']), (2, 4))
        self.assertEqual(facts['split.overlap']['overlap_count'], 1)
        self.assertEqual(facts['split.overlap']['overlap_sample'], ['row-2'])

    def test_missing_rows_are_unknown_not_zero_accuracy(self):
        self.doc['experiment'].update(test_rows=[], train_ids=[])
        facts = {f['id']: f for f in self.module.compute_facts(self.doc)['facts']}
        self.assertIsNone(facts['accuracy']['ratio'])
        self.assertIsNone(facts['confusion.label.0']['recall']['ratio'])
        self.assertEqual(facts['accuracy.reported_comparison']['status'], 'unverified')
        self.assertEqual(facts['split.overlap']['status'], 'unverified')

    def test_full_row_evidence_hash_and_compact_digest_not_truncated(self):
        self.doc['experiment']['test_rows'] *= 1
        result = self.module.compute_facts(self.doc)
        compact = self.module.computed_facts_digest(result)
        self.assertEqual(compact['facts_hash'], result['facts_hash'])
        self.assertEqual(compact['input_hash'], result['input_hash'])
        self.assertNotIn('test_rows', compact)
        self.assertEqual(len(compact['facts']), len(result['facts']))
        self.assertLess(len(str(compact)), len(str(result)))

    def test_transported_facts_preserve_numeric_types_as_well_as_values(self):
        self.doc['experiment']['test_rows'] = [{'id': 'one', 'y_true': 1, 'y_pred': 1}]
        facts = self.module.compute_facts(self.doc)
        facts['facts'][0]['correct_count'] = True
        with self.assertRaises(ValueError):
            self.module.validate_computed_facts(self.doc, facts)


class PrecisionTests(unittest.TestCase):
    def test_declared_rounding_accepts_66_67_percent_but_legacy_is_exact(self):
        doc = twelve_rows()
        self.assertEqual(engine.audit_role('statistics', doc)['checks']['statistics.accuracy'], 'confirmed')
        doc['experiment']['reported_accuracy_decimals'] = 2
        self.assertEqual(engine.audit_role('statistics', doc)['checks']['statistics.accuracy'], 'clear')

    def test_helper_uses_half_unit_in_percentage_not_ratio(self):
        self.assertTrue(hasattr(engine, 'compare_reported_accuracy'), 'Missing shared comparison helper')
        compare = engine.compare_reported_accuracy
        self.assertTrue(compare(2, 3, 0.6667, 2)['compatible'])
        self.assertFalse(compare(2, 3, 0.6668, 2)['compatible'])
        self.assertTrue(compare(3, 4, 0.755, 0)['compatible'])
        self.assertFalse(compare(3, 4, 0.75500001, 0)['compatible'])
        self.assertFalse(compare(3, 4, 0.95, 0)['compatible'])
        self.assertEqual(compare(3, 4, 0.75, 12)['mode'], 'declared_rounding')
        self.assertTrue(compare(3, 4, 0.750000001)['compatible'])
        self.assertFalse(compare(3, 4, 0.7500001)['compatible'])

    def test_precision_requires_nonboolean_int_range_and_reported_value(self):
        for precision in (None, True, False, -1, 13, 2.0, '2', [], {}):
            doc = twelve_rows()
            doc['experiment']['reported_accuracy_decimals'] = precision
            with self.subTest(precision=precision), self.assertRaises(ValueError):
                engine.validate_input(doc)
        doc = twelve_rows()
        doc['experiment']['reported_accuracy_decimals'] = 2
        del doc['experiment']['reported_accuracy']
        with self.assertRaises(ValueError):
            engine.validate_input(doc)

    def test_precision_change_reruns_statistics_and_reopens_closed_ticket(self):
        doc = twelve_rows()
        first = engine.review(doc)
        rounded = copy.deepcopy(doc)
        rounded['experiment']['reported_accuracy_decimals'] = 2
        second = engine.rebuttal(first, rounded)
        self.assertIn('statistics', second['rebuttal']['changed_roles'])
        self.assertIn('statistics.accuracy', second['rebuttal']['closed_ids'])
        third = engine.rebuttal(second, doc)
        self.assertIn('statistics', third['rebuttal']['changed_roles'])
        self.assertEqual(next(f for f in third['findings'] if f['id'] == 'statistics.accuracy')['status'], 'confirmed')


if __name__ == '__main__':
    unittest.main()
