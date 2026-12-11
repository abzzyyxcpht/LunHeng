import copy
import json
import unittest
from pathlib import Path

from prototype.claim_ledger import build_ledger
from prototype.engine import sample_input
from prototype.engine import review
from prototype.report_export import build_author_report
from prototype.ingest import ingest_document
from prototype.numeric_evidence import GROUPS, PAGE_SIZE, numeric_evidence_for_review, numeric_evidence_page


class NumericEvidenceTests(unittest.TestCase):
    def test_reused_role_reopens_only_with_its_signed_origin_and_matching_current_spans(self):
        from prototype.engine import rebuttal, seal
        path = Path(__file__).resolve().parents[2] / 'examples' / '数值主张摘录_离线演示.json'
        old = json.loads(path.read_text(encoding='utf-8-sig'))['reviews'][0]
        for initial in (old, review(old['input_snapshot'])):
            updated = copy.deepcopy(initial['input_snapshot'])
            updated['references'] = []
            second = rebuttal(initial, updated)
            third = rebuttal(second, updated, '材料与上一版相同')
            ledger = next(r for r in initial['roles'] if r['id'] == 'ledger')
            self.assertEqual(next(r for r in second['roles'] if r['id'] == 'ledger'), ledger)
            self.assertEqual(second['rebuttal']['changed_roles'], ['references'])
            expected = numeric_evidence_for_review(initial, 'typed')
            self.assertEqual(numeric_evidence_for_review(third, 'typed'), expected)
            self.assertEqual(expected['bound_input_hash'], initial['input_hash'])
            with self.assertRaisesRegex(ValueError, '不一致'):
                numeric_evidence_page(updated, ledger['ledger_hash'], 'typed')
            broken = copy.deepcopy(third)
            broken['events'][0]['input_hash'] = '0' * 64
            with self.assertRaisesRegex(ValueError, '校验'):
                numeric_evidence_for_review(broken, 'typed')
            shifted = copy.deepcopy(updated)
            shifted['manuscript']['paragraphs'][1]['text'] = '新增上下文。' + shifted['manuscript']['paragraphs'][1]['text']
            with_new_spans = rebuttal(third, shifted)
            index = next(i for i,r in enumerate(with_new_spans['roles']) if r['id'] == 'ledger')
            with_new_spans['roles'][index] = ledger
            wrong_ledger = seal(with_new_spans, third['events'], 'targeted-re-review')
            with self.assertRaisesRegex(ValueError, '不一致'):
                numeric_evidence_for_review(wrong_ledger, 'typed')
    def test_issued_sample_and_new_review_open_their_own_split_readings(self):
        from prototype.engine import rebuttal, restore_review, verify_review
        from prototype.ledger_rules import verify_ledger_result
        path = Path(__file__).resolve().parents[2] / 'examples' / '数值主张摘录_离线演示.json'
        old = json.loads(path.read_text(encoding='utf-8-sig'))['reviews'][0]
        doc = old['input_snapshot']
        fresh = review(doc)
        self.assertEqual(restore_review(old, fresh), old)
        for snapshot, splits in [(old, ['train', 'train']), (fresh, ['train', 'test'])]:
            self.assertTrue(verify_review(snapshot))
            role = next(r for r in snapshot['roles'] if r['id'] == 'ledger')
            self.assertTrue(verify_ledger_result(role, doc))
            page = numeric_evidence_page(doc, role['ledger_hash'], 'typed')
            self.assertEqual(page['legacy_split'], snapshot is old)
            rows = page['rows']
            self.assertEqual([r['split'] for r in rows if r.get('paragraph_id') == 'P2'], splits)
            again = rebuttal(snapshot, doc, '稿件没有变化。')
            self.assertEqual((again['roles'], again['findings']), (snapshot['roles'], snapshot['findings']))
            self.assertEqual((again['rebuttal']['changed_roles'], again['rebuttal']['closed_ids']), ([], []))

    def test_export_uses_reviewed_counts(self):
        result = review(sample_input())
        stats = next(role['ledger_stats'] for role in result['roles'] if role['id'] == 'ledger')
        report = build_author_report({'review': result})
        self.assertIn('本版数值底稿', report['html'])
        values = [str(stats[k]) for k in ('typed', 'unresolved', 'qualified', 'modifier', 'excluded')]
        self.assertIn('| ' + ' | '.join(values) + ' |', report['markdown'])

    def test_bundled_public_papers_reopen_a_real_figure_and_an_unclassified_count(self):
        papers = Path(__file__).resolve().parents[1] / 'data' / 'public_papers'
        for name, group, value, category in [
            ('2020.emnlp-main.609.pdf', 'typed', '0.001', 'p_value'),
            ('2021.naacl-main.365.pdf', 'unresolved', '5,049', 'role_unreadable'),
        ]:
            with self.subTest(paper=name):
                doc = ingest_document(name, (papers / name).read_bytes())['document']
                ledger = build_ledger(doc)
                first = numeric_evidence_page(doc, ledger['ledger_hash'], group)
                hit = next(row for row in first['rows'] if row['quote'] == value)
                paragraph = next(p for p in doc['manuscript']['paragraphs'] if p['id'] == hit['paragraph_id'])
                self.assertEqual(paragraph['page'], 1)
                self.assertEqual(paragraph['text'][hit['start']:hit['end']], value)
                self.assertEqual(hit['role'] or hit['reason'], category)

    def test_all_groups_match_the_reviewed_ledger_and_reopen_verbatim_slices(self):
        doc = sample_input()
        for i in range(PAGE_SIZE + 4):
            doc['manuscript']['paragraphs'].append({'id': 'extra-' + str(i), 'text': f'🧪 标记 {710 + i}。'})
        paragraphs = {p['id']: p['text'] for p in doc['manuscript']['paragraphs']}
        ledger = build_ledger(doc)
        self.assertGreater(ledger['stats']['unresolved'], PAGE_SIZE)
        for group in GROUPS:
            expected = ledger['stats'][group]
            seen = []
            for offset in range(0, expected + 1, PAGE_SIZE):
                page = numeric_evidence_page(doc, ledger['ledger_hash'], group, offset)
                self.assertEqual(page['total'], expected)
                for item in page['rows']:
                    seen.append(item)
                    if item['source'] != 'records':
                        text = paragraphs[item['paragraph_id']]
                        self.assertEqual(text[item['start']:item['end']], item['quote'])
            self.assertEqual(len(seen), expected)

    def test_records_without_manuscript_paragraphs_and_stale_hash(self):
        doc = {'manuscript': {}, 'experiment': {'test_rows': [{'id': 'X', 'y_true': 1, 'y_pred': 1}]}}
        ledger_hash = build_ledger(doc)['ledger_hash']
        rows = numeric_evidence_page(doc, ledger_hash, 'typed')['rows']
        self.assertTrue(rows)
        self.assertTrue(all(r['source'] == 'records' and r['ref'] == 'experiment.test_rows' for r in rows))
        changed = copy.deepcopy(doc)
        changed['experiment']['test_rows'][0]['y_pred'] = 0
        with self.assertRaisesRegex(ValueError, '不一致'):
            numeric_evidence_page(changed, ledger_hash, 'typed')
        for group, offset in [('other', 0), ('typed', -1), ('typed', True)]:
            with self.assertRaises(ValueError):
                numeric_evidence_page(doc, ledger_hash, group, offset)
