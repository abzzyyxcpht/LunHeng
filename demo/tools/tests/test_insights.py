import unittest

from prototype.insights import build_insights


def document():
    return {
        'manuscript': {'title': '测试稿件', 'paragraphs': [
            {'id': 'p1', 'text': '正文一', 'page': 1, 'source_path': 'main.tex',
             'source_ranges': [{'source_path': 'main.tex', 'line_start': 3, 'line_end': 5}]},
            {'id': 'p2', 'text': '正文二', 'page': 2},
            {'id': 't1', 'kind': 'table', 'text': '表 1', 'page': 3,
             'table': {'source_cells': [[{'source_path': 'tables/t1.tex', 'line_start': 9, 'line_end': 9}]]}},
        ]},
        'experiment': {'test_rows': [{'id': 'x1'}, {'id': 'x2'}]},
        'references': [{'id': 'R1', 'doi': '10.1000/example'}],
    }


def review():
    return {
        'version': 2,
        'summary': {'confirmed': 2, 'unverified': 1, 'resolved': 1},
        'findings': [
            {'id': 'F1', 'severity': 'high', 'status': 'confirmed',
             'anchors': [{'kind': 'span', 'ref': 'p1', 'paragraph_id': 'p1'}]},
            {'id': 'F2', 'severity': 'medium', 'status': 'resolved',
             'anchors': [{'kind': 'span', 'ref': 'p1', 'paragraph_id': 'p1'}]},
            {'id': 'F3', 'severity': 'low', 'status': 'unverified',
             'anchors': [{'kind': 'cell', 'ref': 't1', 'paragraph_id': 't1'}]},
            {'id': 'F4', 'severity': 'high', 'status': 'confirmed', 'anchors': []},
        ],
    }


class InsightsTests(unittest.TestCase):
    def test_counts_status_severity_and_high_open(self):
        data = build_insights(document(), review())
        self.assertEqual(data['findings']['total'], 4)
        self.assertEqual(data['findings']['by_status'],
                         {'confirmed': 2, 'unverified': 1, 'resolved': 1, 'clear': 0})
        self.assertEqual(data['findings']['by_severity'], {'high': 2, 'medium': 1, 'low': 1})
        self.assertEqual(data['findings']['high_open'], 2)

    def test_anchor_coverage_names_the_orphan(self):
        data = build_insights(document(), review())
        self.assertEqual(data['evidence']['anchored_findings'], 3)
        self.assertEqual(data['evidence']['anchored_coverage'], 0.75)
        self.assertEqual(data['evidence']['orphan_findings'], ['F4'])

    def test_source_linked_requires_a_source_location(self):
        data = build_insights(document(), review())
        self.assertEqual(data['evidence']['source_linked_findings'], 3)
        self.assertEqual(data['evidence']['source_linked_coverage'], 0.75)
        self.assertEqual(data['evidence']['unlinked_findings'], [])

    def test_anchor_without_source_is_listed_as_unlinked(self):
        doc = {'manuscript': {'paragraphs': [{'id': 'p9', 'text': '无来源'}]}}
        data = build_insights(doc, {'findings': [
            {'id': 'F9', 'severity': 'low', 'status': 'unverified',
             'anchors': [{'kind': 'span', 'ref': 'p9', 'paragraph_id': 'p9'}]}]})
        self.assertEqual(data['evidence']['anchored_findings'], 1)
        self.assertEqual(data['evidence']['source_linked_findings'], 0)
        self.assertEqual(data['evidence']['unlinked_findings'], ['F9'])

    def test_material_and_sources(self):
        data = build_insights(document(), review(), provenance={'filename': 'probe.pdf', 'page_count': 3})
        self.assertEqual(data['material']['paragraphs'], 3)
        self.assertEqual(data['material']['tables'], 1)
        self.assertEqual(data['material']['experiment_rows'], 2)
        self.assertEqual(data['material']['references'], 1)
        self.assertEqual(data['material']['source_documents'], 3)
        self.assertEqual(data['material']['source_files'], ['probe.pdf', 'main.tex', 'tables/t1.tex'])

    def test_pdf_page_counts_as_a_traceable_source(self):
        doc = {'manuscript': {'paragraphs': [{'id': 'p1', 'text': 'x', 'page': 3}]}}
        rev = {'findings': [{'id': 'F1', 'severity': 'low', 'status': 'confirmed',
                             'anchors': [{'kind': 'span', 'ref': 'p1', 'paragraph_id': 'p1'}]}]}
        data = build_insights(doc, rev, provenance={'media_type': 'application/pdf', 'filename': 'a.pdf'})
        self.assertEqual(data['evidence']['source_linked_findings'], 1)
        plain = build_insights(doc, rev)
        self.assertEqual(plain['evidence']['source_linked_findings'], 0)

    def test_zero_denominators_are_null_not_fake_percent(self):
        data = build_insights({'manuscript': {'paragraphs': []}}, {'findings': []})
        self.assertIsNone(data['evidence']['anchored_coverage'])
        self.assertIsNone(data['resolution']['rate'])
        self.assertEqual(data['findings']['total'], 0)

    def test_resolution_rate_uses_confirmed_plus_resolved(self):
        data = build_insights(document(), review())
        self.assertEqual(data['resolution'], {'resolved': 1, 'confirmed': 2, 'rate': 0.3333, 'denominator': 3})

    def test_malformed_findings_do_not_raise(self):
        data = build_insights(document(), {'findings': [None, {'anchors': 'bad'}, {}]})
        self.assertEqual(data['findings']['total'], 2)
        self.assertEqual(data['evidence']['orphan_findings'], ['未命名工单', '未命名工单'])

    def test_role_coverage_uses_actual_checks_and_names_missing_roles(self):
        rev = review()
        rev['roles'] = [
            {'id': 'data', 'name': '数据完整性', 'checks': {'data.leakage': 'confirmed'}, 'findings': []},
            {'id': 'statistics', 'name': '统计复核', 'checks': {'statistics.accuracy': 'clear'}, 'findings': []},
        ]
        data = build_insights(document(), rev)
        self.assertEqual(data['coverage']['executed_roles'], 2)
        self.assertEqual(data['coverage']['expected_roles'], 5)
        self.assertEqual(data['coverage']['role_coverage'], 0.4)
        self.assertEqual(data['coverage']['checks'], {'total': 2, 'clear': 1, 'confirmed': 1, 'unverified': 0, 'failed': 0})
        self.assertEqual([r['status'] for r in data['coverage']['roles']], ['executed', 'executed', 'not_recorded', 'not_recorded', 'not_recorded'])

    def test_missing_role_records_have_null_coverage_not_zero_percent(self):
        data = build_insights(document(), review())
        self.assertEqual(data['coverage']['executed_roles'], 0)
        self.assertIsNone(data['coverage']['role_coverage'])
        self.assertEqual(data['coverage']['checks']['total'], 0)

    def test_submission_checklist_is_actionable_without_claiming_acceptance(self):
        data = build_insights(document(), review(), material_changed=True)
        items = {item['id']: item for item in data['submission_checklist']}
        self.assertEqual(items['material-current']['status'], 'attention')
        self.assertEqual(items['high-open']['status'], 'attention')
        self.assertEqual(items['author-confirm']['status'], 'confirm')
        self.assertEqual(items['report']['status'], 'attention')
        self.assertNotIn('ready_for_acceptance', data)

    def test_targeted_recheck_exposes_changed_retained_and_unresolved(self):
        previous = review()
        current = review()
        current['version'] = 3
        current['rebuttal'] = {'changed_roles': ['statistics'], 'closed_ids': ['F1'], 'response': '已修订'}
        current['roles'] = [
            {'id': role, 'name': role, 'checks': {}, 'findings': []}
            for role in ('data', 'statistics', 'scope', 'references', 'ledger')
        ]
        data = build_insights(document(), current, history=[previous, current])
        self.assertEqual(data['recheck']['changed_roles'], ['statistics'])
        self.assertEqual(data['recheck']['retained_roles'], ['data', 'scope', 'references', 'ledger'])
        self.assertEqual(data['recheck']['unresolved_after'], ['F3', 'F4'])
        self.assertEqual(data['recheck']['denominator'], 3)


if __name__ == '__main__':
    unittest.main()
