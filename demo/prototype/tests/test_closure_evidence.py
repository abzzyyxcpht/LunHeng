import copy
import unittest
from pathlib import Path
from unittest.mock import patch

from prototype.closure_evidence import build_closure_evidence
from prototype.engine import rebuttal, review, sample_input, sample_revision
from prototype.ingest import ingest_document
from prototype.tables import validate_table

DATA = Path(__file__).resolve().parents[1] / 'data'


def latex(name):
    return ingest_document(name, (DATA / name).read_bytes())['document']


def items(result):
    return {item['id']: item for item in result['items']}


def changed_words(row, side):
    return [row[side]['text'][d[side + '_start']:d[side + '_end']] for d in row['changes']]


class ClosureEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.original = latex('latex_showcase.tex')
        self.revised = latex('latex_showcase_revised.tex')
        self.first = review(self.original)
        self.second = rebuttal(self.first, self.revised)

    def test_xnet_four_closures_show_actual_changes_once_per_ticket(self):
        result = build_closure_evidence(self.second, [self.first, self.second])
        self.assertEqual(result['status'], 'available')
        self.assertEqual((result['before']['chain_head'], result['after']['input_hash']),
                         (self.first['integrity']['chain_head'], self.second['input_hash']))
        actual = items(result)
        self.assertEqual(set(actual), set(self.second['rebuttal']['closed_ids']))
        changes = {k: [r for r in i['evidence'] if r['status'] == 'changed'] for k, i in actual.items()}
        self.assertEqual([len(rows) for rows in changes.values()], [1] * 4)
        for rows in changes.values():
            row, = rows
            for d, key in ((self.original, 'before'), (self.revised, 'after')):
                point = row[key]
                p = next(p for p in d['manuscript']['paragraphs'] if p['id'] == point['ref'])
                self.assertEqual(p['text'][point['start']:point['end']], point['text'])
                self.assertIn('行', point['location'])
        accuracy, = changes['ledger.table_conflict.accuracy.test.xnet']
        self.assertEqual((changed_words(accuracy,'before'), changed_words(accuracy,'after')), (['92.4%'], ['91.4%']))
        sig, = changes['ledger.significance.PG1-P5']
        self.assertEqual([s.strip() for s in changed_words(sig,'after')], ['not'])
        a, b = 'ledger.table_conflict.sample.test.cifar-10', 'ledger.table_partition.t1.cifar-10'
        for ident, shared in ((a, b), (b, a)):
            row, = changes[ident]
            self.assertEqual((row['before']['text'],row['after']['text'],row['shared_with']), ('9,000','10,000',[shared]))
        self.assertFalse(accuracy['shared_with'])

    def test_wrong_run_unavailable_and_tampered_parent_or_current_refused(self):
        other = review(sample_input())
        for history in ([], [other], [self.second, other]):
            out = build_closure_evidence(self.second, history)
            self.assertEqual(out['status'], 'missing_previous')
            self.assertIsNone(out['before'])
            self.assertTrue(all(not i['evidence'] for i in out['items']))
        damaged = copy.deepcopy(self.first)
        damaged['input_snapshot']['manuscript']['title'] += '?'
        with self.assertRaises(ValueError):
            build_closure_evidence(self.second, [damaged])
        tampered = copy.deepcopy(self.second)
        tampered['events'][-1]['previous_hash'] = other['integrity']['chain_head']
        with self.assertRaises(ValueError):
            build_closure_evidence(tampered, [self.first])
        same = rebuttal(self.second, self.revised, '情况说明')
        self.assertEqual(build_closure_evidence(same,[self.first,self.second])['items'], [])
        self.assertEqual(build_closure_evidence(self.first,[])['status'], 'no_closures')

    def test_word_short_numeric_edit_is_located_by_text_after_reordering(self):
        def word(edition):
            path = DATA.parents[1] / 'examples' / f'XNet_{edition}.docx'
            return ingest_document(path.name, path.read_bytes())['document']
        first = review(word('初稿'))
        revised = word('修订稿')
        paragraphs = revised['manuscript']['paragraphs']
        abstract = next(p for p in paragraphs if '91.4%' in p['text'] and p.get('kind') != 'table')
        abstract['id'] = 'moved-abstract'
        paragraphs.remove(abstract)
        paragraphs.append(abstract)
        def comparison():
            ticket, = build_closure_evidence(rebuttal(first, revised), [first])['items']
            return next(row for row in ticket['evidence'] if row.get('before', {}).get('kind') == 'paragraph')
        row = comparison()
        self.assertEqual(row['status'], 'changed')
        self.assertEqual((changed_words(row, 'before'), changed_words(row, 'after')), (['92.4%'], ['91.4%']))
        self.assertEqual(row['after']['ref'], 'moved-abstract')
        paragraphs.append({**abstract, 'id': 'another-copy'})
        self.assertEqual(comparison()['status'], 'ambiguous')

    def test_duplicate_revised_passage_never_uses_the_matching_id_as_a_tiebreaker(self):
        revised = copy.deepcopy(self.revised)
        rows = revised['manuscript']['paragraphs']
        passage = next(p for p in rows if p['id'] == 'PG1-P1')
        rows.append({**passage, 'id': 'another-id'})
        result = build_closure_evidence(rebuttal(self.first,revised), [self.first])
        ticket = items(result)['ledger.table_conflict.accuracy.test.xnet']
        row = next(r for r in ticket['evidence'] if r['before']['kind'] == 'paragraph')
        self.assertEqual((row['status'], row['after'], row['changes']), ('ambiguous', None, []))

    def test_a_moved_unique_quote_and_table_keep_the_new_locator(self):
        revised = copy.deepcopy(self.revised)
        rows = revised['manuscript']['paragraphs']
        for pid, new_pid in (('PG1-P1','new-abstract'),('PG1-T1','new-count-table')):
            p = next(p for p in rows if p['id'] == pid)
            p['id'] = new_pid
            rows.remove(p)
            rows.append(p)
        pairs = items(build_closure_evidence(rebuttal(self.first,revised),[self.first]))
        self.assertEqual(pairs['ledger.table_conflict.accuracy.test.xnet']['evidence'][0]['after']['ref'], 'new-abstract')
        self.assertEqual(pairs['ledger.table_conflict.sample.test.cifar-10']['evidence'][0]['after']['ref'], 'new-count-table')

    def test_structured_fields_survive_rewritten_prose_and_do_not_depend_on_row_order(self):
        a, d = review(sample_input()), sample_revision()
        d['experiment']['test_rows'].reverse()
        result = items(build_closure_evidence(rebuttal(a,d),[a]))
        leakage = result['data.leakage']['evidence'][0]
        self.assertIn('S007、S008', leakage['before']['text'])
        self.assertIn('重叠 0 条', leakage['after']['text'])
        acc = result['statistics.accuracy']['evidence']
        self.assertEqual((acc[0]['before']['text'], acc[0]['after']['text']), ('95%', '75%'))
        unchanged = next(row for row in acc if row['before']['ref'] == 'experiment.test_rows')
        self.assertEqual(unchanged['status'], 'unchanged')
        self.assertEqual(result['scope.generalization']['evidence'][0]['after']['text'], '本地范围')
        rewritten = next(row for row in acc if row['before']['ref'] == 'P3')
        self.assertEqual((rewritten['status'],rewritten['after']), ('unmatched', None))

    def test_removed_paragraph_is_not_replaced_by_the_next_paragraph_at_its_index(self):
        a, d = review(sample_input()), sample_revision()
        d['manuscript']['paragraphs'] = [p for p in d['manuscript']['paragraphs'] if p['id'] != 'P3']
        result = items(build_closure_evidence(rebuttal(a,d),[a]))['statistics.accuracy']
        removed = next(r for r in result['evidence'] if r['before']['ref'] == 'P3')
        self.assertEqual((removed['status'], removed['after'], removed['changes']), ('missing', None, []))
        self.assertEqual(result['status'], 'partial')

    def test_duplicate_table_label_never_picks_a_matching_ordinal(self):
        d = copy.deepcopy(self.revised)
        table = next(p for p in d['manuscript']['paragraphs'] if p['id'] == 'PG1-T1')
        d['manuscript']['paragraphs'].append({**copy.deepcopy(table), 'id': 'T1-copy'})
        pairs = items(build_closure_evidence(rebuttal(self.first,d),[self.first]))
        item = pairs['ledger.table_partition.t1.cifar-10']
        self.assertTrue(all(r['status'] == 'ambiguous' and r['after'] is None for r in item['evidence']))

    def test_identical_numbers_in_a_distinct_table_do_not_share_edits(self):
        for doc in (self.original, self.revised):
            rows = doc['manuscript']['paragraphs']
            table = copy.deepcopy(next(p for p in rows if p['id'] == 'PG1-T1'))
            table['id'] = 'PG1-T3'
            table['table'].update(label='tab:other', number='3')
            table['text'] = table['text'].replace('CIFAR-10', 'CIFAR-20').replace('表 1', '表 3')
            rows.append(table)
        a = review(self.original)
        pairs = items(build_closure_evidence(rebuttal(a,self.revised),[a]))
        other = pairs['ledger.table_partition.t3.cifar-20']['evidence'][0]
        self.assertEqual((other['before']['text'],other['after']['text'],other['shared_with']), ('9,000','10,000',[]))

    def test_many_ticket_anchors_validate_each_version_of_a_table_once(self):
        text = ('Table 1: Dataset statistics (number of images).\n\n'
                '| Dataset | Train | Val | Test | Total |\n|---|---|---|---|---|\n'
                + ''.join(f'| CIFAR-{i} | 75 | 15 | 9 | 100 |\n' for i in range(75)))
        a = review(ingest_document('a.md', text.encode())['document'])
        b = rebuttal(a, ingest_document('b.md', text.replace(' | 9 |', ' | 10 |').encode())['document'])
        with patch('prototype.closure_evidence.validate_table', wraps=validate_table) as check:
            out = build_closure_evidence(b, [a])
        self.assertEqual(len(out['items']), 75)
        self.assertEqual(check.call_count, 2)
