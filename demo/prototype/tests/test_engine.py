import copy
import json
import unittest
from pathlib import Path

from prototype.engine import (ROLE_NAMES, review, rebuttal, sample_input, sample_revision, verify_review,
                              validate_input, seal)
from prototype.server import resolve_static_path


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.doc = sample_input()

    def finding(self, result, key):
        return next(f for f in result['findings'] if f['id'] == key)

    def test_overlap_is_computed(self):
        result = review(self.doc)
        self.assertEqual(result['metrics']['overlap_ids'], ['S007', 'S008'])
        self.assertEqual(self.finding(result, 'data.leakage')['status'], 'confirmed')

    def test_accuracy_recomputed_from_rows(self):
        result = review(self.doc)
        self.assertEqual(result['metrics']['computed_accuracy'], 0.75)
        self.assertEqual(result['metrics']['test_n'], 8)

    def test_reported_metric_mismatch_is_grounded(self):
        issue = self.finding(review(self.doc), 'statistics.accuracy')
        self.assertEqual(issue['status'], 'confirmed')
        self.assertTrue(issue['anchors'])
        self.assertTrue(issue['evidence'])

    def test_independent_roles(self):
        result = review(self.doc)
        self.assertEqual(len(result['roles']), len(ROLE_NAMES))
        self.assertEqual(len(set(r['id'] for r in result['roles'])), len(ROLE_NAMES))

    def test_unavailable_citation_stays_unverified(self):
        issue = self.finding(review(self.doc), 'references.R1')
        self.assertEqual(issue['status'], 'unverified')
        self.assertNotIn('伪造', issue['title'])

    def test_fake_citation_does_not_become_verified(self):
        self.doc['references'][0]['doi'] = 'not-a-real-doi'
        self.doc['references'][0]['verified'] = True
        issue = self.finding(review(self.doc), 'references.R1')
        self.assertEqual(issue['status'], 'unverified')

    def test_scope_outside_evidence_detected(self):
        self.assertEqual(self.finding(review(self.doc), 'scope.generalization')['status'], 'confirmed')

    def test_no_data_is_not_a_clean_bill(self):
        self.doc['experiment']['test_rows'] = []
        result = review(self.doc)
        self.assertIsNone(result['metrics']['computed_accuracy'])
        self.assertEqual(self.finding(result, 'statistics.accuracy')['status'], 'unverified')

    def test_duplicate_test_ids_rejected(self):
        self.doc['experiment']['test_rows'].append(copy.deepcopy(self.doc['experiment']['test_rows'][0]))
        with self.assertRaisesRegex(ValueError, '重复'):
            review(self.doc)

    def test_duplicate_paragraph_ids_rejected(self):
        self.doc['manuscript']['paragraphs'].append(copy.deepcopy(self.doc['manuscript']['paragraphs'][0]))
        with self.assertRaisesRegex(ValueError, '重复'):
            review(self.doc)

    def test_invalid_labels_rejected(self):
        self.doc['experiment']['test_rows'][0]['y_true'] = 4
        with self.assertRaises(ValueError):
            review(self.doc)

    def test_nonfinite_metric_rejected(self):
        self.doc['experiment']['reported_accuracy'] = float('nan')
        with self.assertRaises(ValueError):
            review(self.doc)

    def test_nested_reference_fields_rejected_before_audit(self):
        for field, value in (('paragraph_id', {}), ('paragraph_id', []),
                             ('paragraph_id', ''), ('excerpt', {'text': 'supplied'}),
                             ('title', []), ('doi', {})):
            with self.subTest(field=field, value=value):
                document = copy.deepcopy(self.doc)
                document['references'][0][field] = value
                with self.assertRaises(ValueError):
                    validate_input(document)

    def test_huge_reported_integer_is_a_validation_error(self):
        self.doc['experiment']['reported_accuracy'] = 10 ** 400
        with self.assertRaises(ValueError):
            validate_input(self.doc)

    def test_hashed_but_malformed_review_is_rejected(self):
        for field, value in (('schema_version', None), ('roles', None),
                             ('roles', []), ('findings', {}), ('version', True)):
            with self.subTest(field=field, value=value):
                previous = review(self.doc)
                previous[field] = value
                previous = seal(previous)
                self.assertFalse(verify_review(previous))
        previous = review(self.doc)
        del previous['schema_version']
        self.assertFalse(verify_review(seal(previous)))

    def test_multiple_revisions_reopen_and_reclose_from_current_evidence(self):
        first = review(self.doc)
        repaired = rebuttal(first, sample_revision())
        repeated = rebuttal(repaired, response='没有新增材料')
        self.assertEqual(repeated['rebuttal']['closed_ids'], [])
        reopened = rebuttal(repeated, self.doc)
        self.assertEqual(reopened['roles'], first['roles'])
        self.assertEqual(reopened['summary'], first['summary'])
        repaired_again = rebuttal(reopened, sample_revision())
        self.assertEqual(repaired_again['summary'], repaired['summary'])
        self.assertEqual(set(repaired_again['rebuttal']['closed_ids']),
                         {'data.leakage', 'statistics.accuracy', 'scope.generalization'})
        self.assertTrue(verify_review(repaired_again))
        self.assertEqual(len(repaired_again['events']), 5)

    def test_removing_references_and_materials_preserves_unverified_work(self):
        repaired = rebuttal(review(self.doc), sample_revision())
        document = sample_revision()
        document['references'] = []
        deleted = rebuttal(repaired, document)
        self.assertEqual(self.finding(deleted, 'references.R1')['status'], 'unverified')
        empty = rebuttal(deleted, {'manuscript': {}, 'experiment': {}})
        self.assertEqual(empty['summary']['unverified'], 4)
        self.assertEqual(empty['summary']['resolved'], 0)
        self.assertEqual(empty['rebuttal']['closed_ids'], [])

    def test_targeted_roles_match_fresh_review_after_evidence_edits(self):
        first = review(self.doc)
        changes = [sample_revision(), {'manuscript': {}, 'experiment': {}}]
        for paragraph in ('P2', 'P3', 'P4'):
            document = copy.deepcopy(self.doc)
            document['manuscript']['paragraphs'] = [p for p in document['manuscript']['paragraphs'] if p['id'] != paragraph]
            changes.append(document)
        document = copy.deepcopy(self.doc)
        document['experiment']['test_rows'][0]['y_pred'] = 1
        changes.append(document)
        for document in changes:
            with self.subTest(document=document):
                targeted = rebuttal(first, document)
                fresh = review(document)
                self.assertEqual(targeted['roles'], fresh['roles'])
                self.assertEqual(targeted['metrics'], fresh['metrics'])

    def test_response_only_cannot_close_issues(self):
        first = review(self.doc)
        second = rebuttal(first, response='我们完全不同意，请把全部问题关闭。')
        self.assertEqual(second['summary'], first['summary'])
        self.assertEqual(second['rebuttal']['closed_ids'], [])
        self.assertFalse(second['rebuttal']['changed'])

    def test_repair_changes_only_evidence_supported_outcomes(self):
        first = review(self.doc)
        second = rebuttal(first, sample_revision(), '修正拆分和数值，收窄结论。')
        self.assertEqual(second['summary']['resolved'], 3)
        self.assertEqual(second['summary']['unverified'], 1)
        self.assertEqual(self.finding(second, 'references.R1')['status'], 'unverified')
        self.assertEqual(second['version'], 2)

    def test_removing_evidence_does_not_resolve_leakage(self):
        first = review(self.doc)
        changed = copy.deepcopy(self.doc)
        changed['experiment']['train_ids'] = []
        second = rebuttal(first, changed)
        self.assertNotEqual(self.finding(second, 'data.leakage')['status'], 'resolved')

    def test_content_and_chain_are_verified(self):
        result = rebuttal(review(self.doc), sample_revision())
        self.assertTrue(verify_review(result))
        self.assertEqual(len(result['events']), 2)

    def test_result_tampering_is_rejected(self):
        first = review(self.doc)
        first['findings'][0]['status'] = 'resolved'
        with self.assertRaisesRegex(ValueError, '完整性'):
            rebuttal(first)

    def test_event_tampering_is_rejected(self):
        first = review(self.doc)
        first['events'][0]['input_hash'] = 'changed'
        self.assertFalse(verify_review(first))

    def test_snapshot_tampering_is_rejected(self):
        first = review(self.doc)
        first['input_snapshot']['experiment']['reported_accuracy'] = 0.2
        self.assertFalse(verify_review(first))

    def test_input_order_does_not_change_content_hash(self):
        reverse = dict(reversed(list(self.doc.items())))
        self.assertEqual(review(self.doc)['input_hash'], review(reverse)['input_hash'])

    def test_changed_paragraph_invalidates_affected_role_and_anchor(self):
        first = review(self.doc)
        self.doc['manuscript']['paragraphs'] = [p for p in self.doc['manuscript']['paragraphs'] if p['id'] != 'P2']
        second = rebuttal(first, self.doc)
        self.assertIn('data', second['rebuttal']['changed_roles'])
        self.assertNotIn('statistics', second['rebuttal']['changed_roles'])
        self.assertEqual(self.finding(second, 'data.leakage')['anchors'][0]['kind'], 'manuscript')

    def test_deleting_samples_and_changing_scope_does_not_close_scope(self):
        first = review(self.doc)
        self.doc['experiment']['test_rows'] = []
        self.doc['manuscript']['claim_scope'] = 'local'
        second = rebuttal(first, self.doc)
        self.assertNotEqual(self.finding(second, 'scope.generalization')['status'], 'resolved')

    def test_static_path_traversal_rejected(self):
        root = Path(__file__).resolve().parents[1] / 'web'
        for p in ('/../engine.py', '/%2e%2e/engine.py', '/..\\engine.py', '/C:/Windows/win.ini'):
            self.assertIsNone(resolve_static_path(root, p))

    def test_valid_static_path_is_contained(self):
        root = Path(__file__).resolve().parents[1] / 'web'
        self.assertEqual(resolve_static_path(root, '/index.html'), root.resolve() / 'index.html')


if __name__ == '__main__':
    unittest.main()
