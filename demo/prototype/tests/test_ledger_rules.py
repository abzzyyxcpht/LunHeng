import copy
import unittest

from prototype.engine import sample_input
from prototype.ledger_rules import (LIMITATIONS, ROLE, audit_ledger, verify_ledger_result)


def document(*paragraphs, experiment=None):
    return {'manuscript': {'paragraphs': [{'id': f'P{index}', 'text': text} for index, text in enumerate(paragraphs, 1)]},
            'experiment': {} if experiment is None else experiment}


def rows(true_labels, predicted):
    return [{'id': f'S{index:03d}', 'y_true': a, 'y_pred': b} for index, (a, b) in enumerate(zip(true_labels, predicted), 1)]


# Twelve binary test rows of which eight are predicted correctly.
TWELVE_ROWS = {'test_rows': rows([1, 0, 1, 1, 0, 1, 0, 0, 1, 1, 0, 1], [1, 0, 1, 0, 0, 1, 0, 1, 1, 0, 0, 0])}


def finding(result, key):
    return next((f for f in result['findings'] if f['id'] == f'ledger.{key}' or f['id'].startswith(f'ledger.{key}.')), None)


class ConflictTests(unittest.TestCase):
    def test_same_metric_disagrees_within_a_paragraph(self):
        result = audit_ledger(document('On the test set, our model reaches an accuracy of 95.0%; '
                                       'the accuracy on the test set is 93.4%.'))
        issue = finding(result, 'metric_conflict')
        self.assertEqual((issue['id'], issue['status'], issue['role'], issue['severity']),
                         ('ledger.metric_conflict.accuracy.test', 'confirmed', ROLE, 'high'))
        self.assertEqual(result['checks'], {'ledger.metric_conflict.accuracy.test': 'confirmed'})
        self.assertIn('95.0%', issue['detail'])
        self.assertIn('93.4%', issue['detail'])
        self.assertEqual([(a['kind'], a['ref'], a['quote']) for a in issue['anchors']],
                         [('span', 'P1', '95.0'), ('span', 'P1', '93.4')])
        self.assertEqual(issue['anchors'][0]['label'], '稿件 §P1 第 1 句 · “95.0”')

    def test_two_paragraphs_need_a_named_dataset_to_be_confirmed(self):
        unnamed = audit_ledger(document('Test accuracy is 95.0%.', 'Test accuracy is 93.4%.'))
        self.assertEqual(finding(unnamed, 'metric_conflict')['status'], 'unverified')
        named = audit_ledger(document('On SST-2, test accuracy is 95.0%.', 'For SST-2, the test accuracy is 93.4%.'))
        self.assertEqual(finding(named, 'metric_conflict')['status'], 'confirmed')

    def test_rounding_and_units_do_not_conflict(self):
        for text in ('Test accuracy is 95%. The same test accuracy is 0.95, or 94.6% at one decimal.',
                     'Test accuracy is 0.6154. Test accuracy is 61.54%.',
                     'Test accuracy is 0.6154.', 'Test accuracy is 61.54%.'):
            result = audit_ledger(document(text))
            self.assertEqual(result['findings'], [], text)
            self.assertIn(result['checks'].get('ledger.metric_conflict.accuracy.test'), (None, 'clear'), text)

    def test_other_splits_datasets_conditions_and_units_are_not_compared(self):
        result = audit_ledger(document(
            'Training accuracy is 99.0%. Test accuracy is 95.0%.',
            'On SST-2, test accuracy is 92.0%. On MNLI, test accuracy is 89.0%.',
            'Test accuracy is 95.0% with augmentation; without it, test accuracy is 90.0%.',
            'The accuracy is 95 for the test set; test accuracy is 95%.'))
        self.assertEqual(result['findings'], [])
        self.assertTrue(result['checks'] and set(result['checks'].values()) == {'clear'}, result['checks'])
        for reason in ('named_dataset_differs', 'condition_stated', 'unit_not_stated'):
            self.assertGreater(result['pairs_not_compared'].get(reason, 0), 0, reason)

    def test_spread_on_one_side_only_stays_unverified(self):
        result = audit_ledger(document('Test accuracy is 93.0% ± 1.0%; test accuracy is 95.0%.'))
        self.assertEqual(finding(result, 'metric_conflict')['status'], 'unverified')

    def test_counts_without_an_adjacent_split_are_never_compared(self):
        # Figure text of a real paper: three corpus sizes after one distant split keyword.
        text = ('We tune on the dev set and then evaluate. Corpus Seed Co-cited Distractor N=601 N=140 N=4,259 '
                'Figure 2: Corpus construction.')
        result = audit_ledger(document(text))
        self.assertEqual(result['findings'], [])
        self.assertIn('split_inferred_on_both', result['pairs_not_compared'])
        spread = audit_ledger(document('We evaluate on the test set with 12 layers and reach an accuracy of 95.0%.',
                                       'Accuracy is 93.0% on the test set.'))
        self.assertEqual(finding(spread, 'metric_conflict')['status'], 'unverified')
        self.assertIn('紧邻', finding(spread, 'metric_conflict')['detail'])

    def test_sample_size_disagrees(self):
        same = audit_ledger(document('The test set contains seventeen records. We evaluate on all nineteen records of the test set.'))
        apart = audit_ledger(document('The test set has seventeen rows.', 'The test set has nineteen rows.'))
        for result in (same, apart):
            issue = finding(result, 'count_conflict')
            self.assertEqual((issue['id'], issue['status'], issue['title']),
                             ('ledger.count_conflict.sample.test', 'confirmed', '同一数据划分的样本量前后不一致'))
        self.assertEqual(same['checks'], {'ledger.count_conflict.sample.test': 'confirmed'})

    def test_prose_correct_count_against_recomputed_rows(self):
        result = audit_ledger(document('On the test set, fourteen correct predictions give an accuracy of 70.6%.', experiment=TWELVE_ROWS))
        issue = finding(result, 'count_conflict')
        self.assertEqual((issue['id'], issue['status'], issue['evidence'][-1]['value']),
                         ('ledger.count_conflict.correct.test', 'confirmed', '8'))
        self.assertIn('experiment.test_rows', [a.get('ref') for a in issue['anchors']])


class ArithmeticTests(unittest.TestCase):
    def test_stated_accuracy_against_eight_of_twelve(self):
        wrong = audit_ledger(document('The test accuracy is 70.6%.', experiment=TWELVE_ROWS))
        issue = finding(wrong, 'ratio')
        self.assertEqual((issue['id'], issue['status'], issue['title']),
                         ('ledger.ratio.test', 'confirmed', '正文准确率与“正确数 / 样本数”算出的值不相容'))
        self.assertIn('66.67%', issue['detail'])
        self.assertEqual(wrong['checks'], {'ledger.ratio.test': 'confirmed'})
        for text in ('The test accuracy is 66.7%.', 'Test accuracy is 0.667.', 'The test accuracy is 0.667.'):
            clean = audit_ledger(document(text, experiment=TWELVE_ROWS))
            self.assertEqual((clean['findings'], clean['checks']), ([], {'ledger.ratio.test': 'clear'}), text)

    def test_numbers_stated_only_in_prose(self):
        result = audit_ledger(document('The test set has 12 rows, 8 of which are correct; accuracy is 83.0%.'))
        self.assertEqual(finding(result, 'ratio')['status'], 'confirmed')
        self.assertEqual(audit_ledger(document('The test set has 12 rows, 8 of which are correct; accuracy is 66.7%.'))['findings'], [])

    def test_a_condition_between_the_numbers_stops_the_rule(self):
        result = audit_ledger(document('The test set has 12 rows, 8 of which are correct. After calibration the test accuracy reaches 83.0%.'))
        self.assertEqual(result['findings'], [])
        self.assertIn('ratio_condition_stated', result['pairs_not_compared'])

    def test_bundled_sample_is_left_to_the_statistics_role(self):
        # The sample's text prints 95% and its typed reported_accuracy is 0.95: one defect, one ticket.
        result = audit_ledger(sample_input())
        # The one check it can make (prose "8 条" against the 8 uploaded training ids) is consistent.
        self.assertEqual(result['findings'], [])
        self.assertEqual(result['checks'], {'ledger.count_conflict.sample.train': 'clear',
                                            'ledger.count_conflict.sample.test': 'clear'})
        typed = copy.deepcopy(sample_input())
        del typed['experiment']['reported_accuracy']
        self.assertEqual(finding(audit_ledger(typed), 'ratio')['id'], 'ledger.ratio.test')

    def test_partition_sum(self):
        open_ended = audit_ledger(document('训练集 7 条，测试集 11 条，共 20 条记录。'))
        self.assertEqual((finding(open_ended, 'partition')['status'], open_ended['checks']),
                         ('unverified', {'ledger.partition': 'unverified'}))
        closed = audit_ledger(document('数据划分为训练集与测试集：训练集 7 条，测试集 11 条，共 20 条记录。'))
        self.assertEqual(finding(closed, 'partition')['status'], 'confirmed')
        clean = audit_ledger(document('训练集 7 条，测试集 11 条，共 18 条记录。'))
        self.assertEqual((clean['findings'], clean['checks']), ([], {'ledger.partition': 'clear'}))

    def test_significance_call(self):
        wrong = audit_ledger(document('We declare a significance threshold of p < 0.02 and observe p = 0.18, which is significant.'))
        issue = finding(wrong, 'significance')
        self.assertEqual((issue['id'], issue['status'], issue['title']),
                         ('ledger.significance.P1', 'confirmed', '显著性结论与给定的 p 值、阈值不相容'))
        self.assertEqual(wrong['checks'], {'ledger.significance.P1': 'confirmed'})
        for text in ('With the threshold p < 0.02, the difference is not significant (p = 0.18).',
                     'Using p < 0.05 as the threshold, p = 0.05 is called significant.',
                     'The threshold is p < 0.05; p = 0.03, which is significant.',
                     'The threshold is p < 0.05; p = 0.18, which is not significant.'):
            self.assertEqual(audit_ledger(document(text))['findings'], [], text)

    def test_a_negative_call_is_evaluated_so_a_correction_closes_the_ticket(self):
        # "not statistically significant" also contains "significant"; it used to be skipped as ambiguous.
        corrected = audit_ledger(document('The gain is not statistically significant (p = 0.08; significance level p < 0.05).'))
        self.assertEqual(corrected['checks'], {'ledger.significance.P1': 'clear'})
        wrong = audit_ledger(document('The gain is not statistically significant (p = 0.01; significance level p < 0.05).'))
        self.assertEqual(wrong['checks'], {'ledger.significance.P1': 'confirmed'})


class ShapeTests(unittest.TestCase):
    def test_result_matches_a_role_result_and_replays(self):
        doc = document('Test accuracy is 95.0%; test accuracy is 93.4%.', experiment={'test_rows': rows([1, 0], [1, 1])})
        frozen = copy.deepcopy(doc)
        result = audit_ledger(doc)
        self.assertEqual((result['id'], result['name'], result['method']), (ROLE, '数值一致性审查员', 'deterministic-claim-ledger'))
        self.assertEqual(result, audit_ledger(doc))
        self.assertEqual(doc, frozen)
        self.assertEqual(result['limitations'], LIMITATIONS)
        self.assertEqual(len(result['ledger_hash']), 64)
        for f in result['findings']:
            self.assertEqual(f['role'], ROLE)
            self.assertIn(f['status'], ('confirmed', 'unverified', 'resolved'))
            self.assertTrue(all(k in f for k in ('id', 'title', 'detail', 'anchors', 'evidence', 'action', 'severity')))
            self.assertTrue(all(a['kind'] in ('span', 'table') for a in f['anchors']))
        self.assertTrue(verify_ledger_result(result, doc))
        result['findings'][0]['anchors'][0]['quote'] = '96.0'
        self.assertFalse(verify_ledger_result(result, doc))

    def test_clean_text_and_unreadable_text_produce_no_findings(self):
        for doc in (document(), document('We propose a method and report nothing numeric.'),
                    document('Section 3.2 discusses layer counts of 12 and 24 in 2021 (see [4] and Fig. 2).')):
            self.assertEqual(audit_ledger(doc)['findings'], [])
            self.assertTrue(verify_ledger_result(audit_ledger(doc), doc))


if __name__ == '__main__':
    unittest.main()
