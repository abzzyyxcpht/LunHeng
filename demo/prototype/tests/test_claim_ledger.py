import copy
import unittest

from prototype.claim_ledger import (CONTEXT_CHARS, LIMITATIONS, build_ledger, span_anchor, verify_span_anchors)
from prototype.engine import sample_input


def document(*paragraphs, experiment=None):
    return {'manuscript': {'paragraphs': [{'id': f'P{index}', 'text': text} for index, text in enumerate(paragraphs, 1)]},
            'experiment': {} if experiment is None else experiment}


def typed(ledger, role=None):
    return [m for m in ledger['mentions'] if m['status'] == 'typed' and (role is None or m['role'] == role)]


class LedgerTests(unittest.TestCase):
    def test_explicit_chinese_sample_assignments_bind_within_their_clause(self):
        cases = [
            ('我们将 8 条记录作为训练集，另取 8 条记录作为独立测试集，两个集合互不重叠。',
             [('8', 'train'), ('8', 'test')]),
            ('将 24 个样本划入测试集；另将 13 条记录作为训练集，5 份数据用作独立的验证集。',
             [('24', 'test'), ('13', 'train'), ('5', 'validation')]),
            ('训练集包含 1,200 条记录，另取 300 条记录作为独立测试集。',
             [('1,200', 'train'), ('300', 'test')]),
        ]
        for text, expected in cases:
            with self.subTest(text=text):
                mentions = build_ledger(document(text))['mentions']
                self.assertEqual([(m['span']['quote'], m['split']) for m in mentions], expected)
                for m in mentions:
                    a, b = m['span']['start'], m['span']['end']
                    self.assertEqual((text[a:b], m['split_source']), (m['span']['quote'], 'adjacent'))

    def test_assignment_does_not_override_alternatives_negation_or_a_named_source(self):
        for phrase in ('4 条记录不能作为测试集', '没有把 4 条记录作为测试集', '若将 4 条记录作为测试集',
                       '4 条记录作为验证集或测试集',
                       '训练集中的 4 条记录作为验证集', '4 条记录用作特征选择'):
            doc = document('先处理训练集，' + phrase + '。')
            with self.subTest(phrase=phrase):
                self.assertEqual(build_ledger(doc), build_ledger(doc, legacy_split_binding=True))

    def test_mentions_bind_to_verbatim_spans(self):
        doc = document('On the test set, our model reaches an accuracy of 95.2% and an F1 of 0.91.')
        ledger = build_ledger(doc)
        self.assertEqual([(m['role'], m['metric'], m['printed']) for m in typed(ledger)], [
            ('metric_value', 'accuracy', '95.2'), ('metric_value', 'f1', '0.91')])
        anchors = [span_anchor(m) for m in ledger['mentions']]
        self.assertTrue(verify_span_anchors(anchors, doc))
        self.assertEqual([a['quote'] for a in anchors], ['95.2', '0.91'])
        anchors[0]['quote'] = '96.2'
        self.assertFalse(verify_span_anchors(anchors, doc))

    def test_counts_and_phrases(self):
        doc = document('The test set contains 1,950 records. Nine of which are correct, so 9 of 20 pass.',
                       'We get eight correct predictions out of twelve on the dev set; accuracy is 66.7%.',
                       'On the test set, of the 19-row table, 12 are correct.', '测试集共有 17 行记录，其中 12 行匹配。')
        ledger = build_ledger(doc)
        found = [(m['role'], m['split'], m['value']) for m in typed(ledger)]
        self.assertIn(('sample_count', 'test', 1950), found)
        self.assertIn(('correct_count', 'test', 9), found)
        self.assertIn(('correct_count', 'validation', 8), found)
        self.assertIn(('sample_count', 'validation', 12), found)
        self.assertIn(('correct_count', 'test', 12), found)
        self.assertIn(('sample_count', 'test', 17), found)
        self.assertNotIn(('sample_count', 'test', 12), found)

    def test_exclusions_are_named(self):
        doc = document('GPT-4 and ResNet-50 were released in 2023 (see Table 1, Figure 2 and [12]). '
                       'Accuracy is 93.4% with 95% CI [92.8, 94.0] over 5-10 epochs.')
        reasons = {item['text']: item['reason'] for item in build_ledger(doc)['excluded']}
        self.assertEqual(reasons['4'], 'embedded')
        self.assertEqual(reasons['50'], 'embedded')
        self.assertEqual(reasons['2023'], 'year')
        self.assertEqual(reasons['1'], 'reference')
        self.assertEqual(reasons['2'], 'reference')
        self.assertEqual(reasons['12'], 'bracketed')
        self.assertEqual(reasons['95'], 'confidence_level')
        self.assertEqual(reasons['92.8'], 'bracketed')
        self.assertEqual(reasons['5'], 'range')
        self.assertEqual([(m['role'], m['metric'], m['reason']) for m in build_ledger(doc)['mentions']],
                         [('metric_value', 'accuracy', 'split_unreadable')])

    def test_hedged_numbers_stay_qualified(self):
        doc = document('About 500 samples were used. Accuracy improved from 90% to 95% after augmentation. '
                       'At least 200 records pass. The mean is 93.0% ± 0.4% and the spread is ± 0.4%.')
        qualified = {m['printed']: m['qualifiers'] for m in build_ledger(doc)['mentions'] if m['status'] == 'qualified'}
        self.assertIn('approx', qualified['500'])
        self.assertIn('transition', qualified['90'])
        self.assertIn('transition', qualified['95'])
        self.assertIn('bound', qualified['200'])
        self.assertIn('uncertainty_only', qualified['0.4'])
        self.assertEqual(typed(build_ledger(doc)), [])

    def test_unreadable_numbers_stay_unresolved(self):
        doc = document('We use 3 layers and a rate of 0.001 for 40% of the data. '
                       'On the calibration set, accuracy reaches 99%. Test accuracy is 95%.')
        ledger = build_ledger(doc)
        unresolved = {(m['printed'], m['reason']) for m in ledger['mentions'] if m['status'] == 'unresolved'}
        self.assertIn(('3', 'role_unreadable'), unresolved)
        self.assertIn(('0.001', 'role_unreadable'), unresolved)
        self.assertIn(('40', 'metric_unreadable'), unresolved)
        self.assertIn(('99', 'split_named_other'), unresolved)
        self.assertEqual([(m['metric'], m['split'], m['split_source']) for m in typed(ledger)], [('accuracy', 'test', 'adjacent')])

    def test_split_evidence_is_graded_and_the_default_needs_direct_evidence(self):
        distant = build_ledger(document('We evaluate on the test set with 12 layers and reach an accuracy of 95.0%.'))
        self.assertEqual([(m['split'], m['split_source']) for m in typed(distant)], [('test', 'window')])
        inherited = build_ledger(document('We evaluate on the test set. Accuracy is 95.0%.'))
        self.assertEqual(typed(inherited)[0]['split_source'], 'paragraph')
        direct = build_ledger(document('Test accuracy is 95.0%.', 'Our model attains an accuracy of 93.4%.'))
        self.assertEqual([m['split_source'] for m in typed(direct)], ['adjacent', 'document_default'])
        weak = build_ledger(document('We evaluate on the test set. Accuracy is 95.0%.', 'Our model attains an accuracy of 93.4%.'))
        self.assertEqual([m['reason'] for m in weak['mentions'] if m['printed'] == '93.4'], ['split_unreadable'])
        two = build_ledger(document('Test accuracy is 95.0%. Training accuracy is 99.0%.', 'Our model attains an accuracy of 93.4%.'))
        self.assertEqual([m['reason'] for m in two['mentions'] if m['printed'] == '93.4'], ['split_unreadable'])
        self.assertEqual([m['split'] for m in typed(two)], ['test', 'train'])

    def test_parameters_and_hyphenated_nouns_are_not_sample_counts(self):
        ledger = build_ledger(document('The module achieves 79.9 sentence-level F1 by retrieving the topk = 3 documents; '
                                        'acc = 91.2% on the test set.'))
        self.assertEqual([(m['metric'], m['split'], m['split_source']) for m in typed(ledger)], [('accuracy', 'test', 'adjacent')])
        self.assertEqual([(m['printed'], m['reason']) for m in ledger['mentions'] if m['status'] == 'unresolved'],
                         [('79.9', 'role_unreadable'), ('3', 'parameter')])

    def test_records_enter_the_ledger_recomputed(self):
        doc = copy.deepcopy(sample_input())
        ledger = build_ledger(doc)
        records = [(m['role'], m['split'], m['value'], m['ref']) for m in ledger['mentions'] if m['source'] == 'records']
        self.assertEqual(records, [('sample_count', 'test', 8, 'experiment.test_rows'),
                                   ('correct_count', 'test', 6, 'experiment.test_rows'),
                                   ('sample_count', 'train', 8, 'experiment.train_ids')])
        self.assertEqual(build_ledger(document('Accuracy is 95%.', experiment={'test_rows': []}))['mentions'][-1]['source'], 'prose')

    def test_ledger_is_deterministic_and_binds_the_document(self):
        doc = document('Test accuracy is 95.0%.', experiment={'test_rows': [{'id': 'a', 'y_true': 1, 'y_pred': 0}]})
        frozen = copy.deepcopy(doc)
        first, second = build_ledger(doc), build_ledger(doc)
        self.assertEqual(first, second)
        self.assertEqual(doc, frozen)
        self.assertEqual(first['input_hash'], second['input_hash'])
        doc['manuscript']['paragraphs'][0]['text'] = 'Test accuracy is 96.0%.'
        self.assertNotEqual(first['input_hash'], build_ledger(doc)['input_hash'])
        self.assertEqual(first['ledger_hash'], build_ledger(frozen)['ledger_hash'])

    def test_stats_and_limits_are_reported(self):
        ledger = build_ledger(document('Test accuracy is 95%. Figure 2 shows 3 layers.'))
        counts = [ledger['stats'][key] for key in ('typed', 'qualified', 'unresolved', 'modifier')]
        self.assertEqual(sum(counts), len(ledger['mentions']))
        self.assertEqual(ledger['stats']['excluded'], len(ledger['excluded']))
        self.assertEqual(ledger['schema_version'], 'lunheng.claim-ledger.v1')
        self.assertEqual(ledger['limitations'], LIMITATIONS)
        ledger = build_ledger(document('The checksum is ' + '9' * 20 + '.'))
        self.assertEqual((ledger['mentions'], ledger['excluded'][0]['reason']), ([], 'not_a_quantity'))

    def test_invalid_paragraphs_are_rejected(self):
        with self.assertRaisesRegex(ValueError, '重复'):
            build_ledger({'manuscript': {'paragraphs': [{'id': 'P1', 'text': 'a'}, {'id': 'P1', 'text': 'b'}]}})
        doc = document('Accuracy is 95%.')
        del doc['manuscript']['paragraphs'][0]['text']
        with self.assertRaisesRegex(ValueError, 'text'):
            build_ledger(doc)

    def test_context_is_capped_and_verifiable(self):
        doc = document('x' * 500 + ' Test accuracy is 95%.')
        ledger = build_ledger(doc)
        mention = typed(ledger)[0]
        self.assertEqual(len(mention['context']['quote']), CONTEXT_CHARS)
        self.assertEqual(mention['context']['index'], 1)
        self.assertTrue(verify_span_anchors([span_anchor(mention)], doc))


if __name__ == '__main__':
    unittest.main()
