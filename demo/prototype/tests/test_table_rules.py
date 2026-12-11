"""Table cells are read by header and row, and compared with prose and other tables only when tied to one subject."""
import copy
import unittest
from pathlib import Path

from prototype.claim_ledger import build_ledger, verify_span_anchors
from prototype.engine import rebuttal, review
from prototype.ingest import ingest_document
from prototype.ledger_rules import audit_ledger, verify_ledger_result

DATA = Path(__file__).resolve().parents[1] / 'data'


def markdown(text):
    return ingest_document('paper.md', text.encode())['document']


def latex(name):
    return ingest_document(name, (DATA / name).read_bytes())['document']


def ids(result, prefix='ledger.table'):
    return {f['id']: f['status'] for f in result['findings'] if f['id'].startswith(prefix)}


RESULTS = ('Table 1: Accuracy (%) on SST-2.\n\n| Model | Val Acc | Test Acc |\n|---|---|---|\n'
           '| BERT | 90.0 | 89.0 |\n| XNet (ours) | 93.0 | 92.0 |\n\n')


class ShowcaseTests(unittest.TestCase):
    def test_planted_table_and_prose_conflicts_are_confirmed(self):
        document = latex('latex_showcase.tex')
        result = audit_ledger(document)
        self.assertEqual(ids(result), {'ledger.table_conflict.sample.test.cifar-10': 'confirmed',
                                       'ledger.table_conflict.accuracy.test.xnet': 'confirmed',
                                       'ledger.table_partition.t1.cifar-10': 'confirmed'})
        self.assertEqual(result['checks']['ledger.table_conflict.accuracy.test.resnet-50'], 'clear')
        accuracy = next(f for f in result['findings'] if f['id'] == 'ledger.table_conflict.accuracy.test.xnet')
        self.assertEqual([a['label'] for a in accuracy['anchors']],
                         ['表 2 · XNet (ours) · Accuracy Test · “91.4”', '稿件 §PG1-P1 第 2 句 · “92.4”'])
        self.assertIn('单位取自表题', ' '.join(str(e['value']) for e in accuracy['evidence']))
        self.assertTrue(verify_ledger_result(result, document))
        self.assertTrue(verify_span_anchors([a for f in result['findings'] for a in f['anchors']], document))

    def test_author_revision_closes_every_ticket_it_fixes(self):
        first = review(latex('latex_showcase.tex'))
        self.assertEqual(first['summary']['confirmed'], 4)
        second = rebuttal(first, latex('latex_showcase_revised.tex'), '按逐行记录改正')
        self.assertEqual(sorted(second['rebuttal']['closed_ids']),
                         ['ledger.significance.PG1-P5', 'ledger.table_conflict.accuracy.test.xnet',
                          'ledger.table_conflict.sample.test.cifar-10', 'ledger.table_partition.t1.cifar-10'])
        self.assertEqual(second['summary']['confirmed'], 0)


class TableReadingTests(unittest.TestCase):
    def mentions(self, text):
        return [m for m in build_ledger(markdown(text))['mentions'] if m['source'] == 'table']

    def test_header_row_and_caption_give_metric_split_subject_and_unit(self):
        cells = self.mentions(RESULTS)
        self.assertEqual([(m['metric'], m['split'], m['table']['subject'], m['unit'], m['table']['unit_from'])
                          for m in cells],
                         [('accuracy', 'validation', 'bert', 'percent', 'caption'), ('accuracy', 'test', 'bert', 'percent', 'caption'),
                          ('accuracy', 'validation', 'xnet', 'percent', 'caption'), ('accuracy', 'test', 'xnet', 'percent', 'caption')])
        self.assertEqual(cells[3]['table']['aliases'], ['xnet', 'ours'])
        self.assertEqual(cells[3]['table']['names'], ['sst-2'])

    def test_bounded_metrics_above_one_read_as_percent_and_others_stay_unstated(self):
        cells = self.mentions('| Model | Test F1 | Test BLEU | Params (M) |\n|---|---|---|---|\n| A | 88.2 | 27.3 | 110 |\n')
        self.assertEqual([(m['metric'], m['unit'], m['status'], m['reason']) for m in cells],
                         [('f1', 'percent', 'typed', None), ('bleu', 'bare', 'typed', None),
                          (None, 'bare', 'unresolved', 'not_a_quantity')])

    def test_own_header_outranks_caption_and_caption_metric_outranks_caption_count_words(self):
        metric = self.mentions('Table 1: Accuracy (%) on the test split.\n\n| Model | Test |\n|---|---|\n| A | 91 |\n')
        self.assertEqual([(m['role'], m['metric'], m['split']) for m in metric], [('metric_value', 'accuracy', 'test')])
        count = self.mentions('Table 1: Accuracy (%) on the test split.\n\n| Model | #Images |\n|---|---|\n| Test | 500 |\n')
        self.assertEqual([(m['role'], m['split']) for m in count], [('sample_count', 'test')])

    def test_open_readings_stay_unresolved(self):
        cells = self.mentions('| Model | Acc | Top-1 Acc | Avg. Acc | Acc Std | Best Acc | Gain |\n|---|---|---|---|---|---|---|\n'
                              '| A | 81.0 | 70.0 | 75.0 | 0.4 | 82.0 | +1.0 |\n')
        self.assertEqual([(m['status'], m['reason']) for m in cells],
                         [('unresolved', 'split_unreadable'), ('unresolved', 'metric_variant'),
                          ('unresolved', 'aggregate_column'), ('unresolved', 'spread_column'),
                          ('qualified', 'qualified')])


class ComparisonTests(unittest.TestCase):
    def test_recheck_rereads_changed_table_structure_with_identical_text(self):
        document = markdown(RESULTS + 'XNet reaches 93% test accuracy on SST-2.')
        table = document['manuscript']['paragraphs'][0]
        original = copy.deepcopy(document)
        # A structured authoring tool initially classified the final row as a header.
        table['table']['header_rows'] = len(table['table']['cells']) - 1
        table['table']['label_columns'] = 0
        first = review(document)
        repaired = rebuttal(first, original)
        self.assertIn('ledger', repaired['rebuttal']['changed_roles'])
        self.assertEqual(ids(repaired), {'ledger.table_conflict.accuracy.test.xnet': 'confirmed'})
        self.assertEqual(ids(repaired), ids(review(original)))

    def test_prose_names_the_row_or_refers_to_ours(self):
        for sentence in ('XNet reaches 92.6% test accuracy on SST-2.', 'On SST-2, our model reaches 92.6% test accuracy.'):
            with self.subTest(sentence=sentence):
                result = audit_ledger(markdown(RESULTS + sentence))
                self.assertEqual(ids(result), {'ledger.table_conflict.accuracy.test.xnet': 'confirmed'})
        clear = audit_ledger(markdown(RESULTS + 'On SST-2, XNet reaches 92.0% test accuracy and BERT 89.0% test accuracy.'))
        self.assertEqual(ids(clear), {})
        self.assertEqual({k: v for k, v in clear['checks'].items() if k.startswith('ledger.table')},
                         {'ledger.table_conflict.accuracy.test.xnet': 'clear', 'ledger.table_conflict.accuracy.test.bert': 'clear'})

    def test_comparison_objects_other_datasets_and_conditions_are_not_compared(self):
        for sentence in ('XNet outperforms BERT, which reaches 85.0% test accuracy on SST-2.',
                         'Our method improves over BERT, reaching 95.0% test accuracy on SST-2.',
                         'On MNLI, XNet reaches 80.0% test accuracy.',
                         'Without pre-training, XNet reaches 80.0% test accuracy on SST-2.',
                         'Test accuracy is 80.0% on SST-2.'):
            with self.subTest(sentence=sentence):
                self.assertEqual(ids(audit_ledger(markdown(RESULTS + sentence))), {})

    def test_unnamed_dataset_with_two_tables_is_not_compared(self):
        other = RESULTS.replace('Table 1', 'Table 2').replace('SST-2', 'MNLI').replace('92.0', '85.0')
        result = audit_ledger(markdown(RESULTS + other + 'XNet reaches 92.6% test accuracy.'))
        self.assertEqual(ids(result), {})
        self.assertGreaterEqual(result['pairs_not_compared'].get('dataset_ambiguous', 0), 1)

    def test_split_inferred_from_caption_is_only_unverified(self):
        text = ('Table 1: Test accuracy (%) on SST-2.\n\n| Model | Acc |\n|---|---|\n| XNet | 92.0 |\n\n'
                'On SST-2, XNet reaches 93.0% test accuracy.')
        self.assertEqual(ids(audit_ledger(markdown(text))), {'ledger.table_conflict.accuracy.test.xnet': 'unverified'})

    def test_two_tables_disagree_on_the_same_row(self):
        ablation = ('Table 2: Ablation on SST-2 (%).\n\n| Model | Test Acc |\n|---|---|\n| XNet (ours) | 91.0 |\n'
                    '| XNet w/o attention | 88.0 |\n\n')
        result = audit_ledger(markdown(RESULTS + ablation))
        finding = next(f for f in result['findings'] if f['id'] == 'ledger.table_conflict.accuracy.test.xnet')
        self.assertEqual((finding['status'], finding['title']), ('confirmed', '两处表格报告的同一数值对不上'))

    def test_two_tables_disagree_on_a_dataset_count(self):
        stats = ('Table 1: Dataset statistics.\n\n| Dataset | Train | Test |\n|---|---|---|\n| D-1 | 800 | 100 |\n\n'
                 'Table 2: Corpus sizes.\n\n| Dataset | Test |\n|---|---|\n| D-1 | 120 |\n')
        self.assertEqual(ids(audit_ledger(markdown(stats))), {'ledger.table_conflict.sample.test.d-1': 'confirmed'})

    def test_partition_by_rows_and_stray_counts(self):
        rows = ('Table 1: Dataset statistics.\n\n| Split | #Images |\n|---|---|\n| Train | 800 |\n| Val | 100 |\n'
                '| Test | 90 |\n| Total | 1000 |\n')
        self.assertEqual(ids(audit_ledger(markdown(rows))), {'ledger.table_partition.t1.images': 'confirmed'})
        self.assertEqual(ids(audit_ledger(markdown(rows.replace('| 90 |', '| 100 |')))), {})
        stray = ('Table 1: Dataset statistics.\n\n| Dataset | Train | Test | Unlabeled | Total |\n|---|---|---|---|---|\n'
                 '| D-1 | 800 | 100 | 50 | 1000 |\n')
        self.assertEqual(ids(audit_ledger(markdown(stray))), {'ledger.table_partition.t1.d-1': 'unverified'})

    def test_prose_only_documents_are_unchanged(self):
        document = {'manuscript': {'paragraphs': [{'id': 'P1', 'text': 'Test accuracy is 95.0%; test accuracy is 93.4%.'}]},
                    'experiment': {}}
        result = audit_ledger(document)
        self.assertEqual([f['id'] for f in result['findings']], ['ledger.metric_conflict.accuracy.test'])
        self.assertFalse(any(key.startswith('ledger.table') for key in result['checks']))


if __name__ == '__main__':
    unittest.main()
