import copy
import unittest

from prototype.evidence_chain import build_evidence_chain


def session():
    document = {'manuscript': {'title': '证据链稿件', 'paragraphs': [
        {'id': 'p1', 'text': '第一段', 'source_path': 'main.tex',
         'source_ranges': [{'source_path': 'main.tex', 'line_start': 4, 'line_end': 6}]},
        {'id': 'p2', 'text': '第二段'},
    ]}, 'experiment': {'test_rows': []}, 'references': []}
    review = {
        'version': 2, 'input_snapshot': document, 'input_hash': 'abc',
        'findings': [
            {'id': 'F1', 'role': 'data', 'title': '规则问题', 'status': 'confirmed', 'severity': 'high',
             'detail': '确定性规则', 'anchors': [{'kind': 'span', 'ref': 'p1', 'paragraph_id': 'p1', 'quote': '第一段'}]},
            {'id': 'F2', 'role': 'scope', 'title': '缺锚点问题', 'status': 'unverified', 'severity': 'low', 'anchors': []},
        ],
        'roles': [{'id': role, 'name': role, 'checks': {}, 'findings': []}
                  for role in ('data', 'statistics', 'scope', 'references', 'ledger')],
        'rebuttal': {'changed_roles': ['data'], 'closed_ids': [], 'response': '继续核对'},
        'summary': {'confirmed': 1, 'unverified': 1, 'resolved': 0},
    }
    previous = copy.deepcopy(review)
    previous['version'] = 1
    previous.pop('rebuttal')
    return {
        'review': review, 'history': [previous, review], 'provenance': {},
        'semantic': {'findings': [{
            'id': 'C1', 'title': '模型候选', 'paragraph_id': 'p1', 'quote': '第一段',
            'reason': '候选解释', 'status': 'retained',
        }], 'withheld_findings': []},
        'expert_panel': {'findings': [{
            'id': 'P1', 'title': '评审团分歧', 'paragraph_id': 'p2', 'quote': '第二段',
            'status': 'disputed', 'reason': '保留分歧',
        }]},
        'counterevidence': {'result': {'decisions': [{
            'candidate_id': 'C1', 'verdict': 'counterevidence_found', 'reason': '可能补足',
            'evidence': [{'paragraph_id': 'p2', 'quote': '第二段'}],
        }]}},
        'triage': [{'sequence': 1, 'candidate_id': 'C1', 'action': 'defer', 'note': '作者稍后核对'}],
    }


class EvidenceChainTests(unittest.TestCase):
    def test_origins_and_edges_keep_deterministic_model_and_author_separate(self):
        chain = build_evidence_chain(session())
        nodes = {node['id']: node for node in chain['nodes']}
        self.assertEqual(nodes['finding:F1']['origin'], 'deterministic')
        self.assertEqual(nodes['candidate:C1']['origin'], 'model')
        self.assertEqual(nodes['author:1']['origin'], 'author')
        self.assertIn('模型候选，不是确定性事实', nodes['candidate:C1']['boundary'])
        self.assertTrue(any(edge['from'] == 'finding:F1' and edge['to'] == 'paragraph:p1' for edge in chain['edges']))
        self.assertTrue(any(edge['from'] == 'author:1' and edge['to'] == 'candidate:C1' for edge in chain['edges']))

    def test_sources_and_missing_anchors_are_explicit(self):
        chain = build_evidence_chain(session())
        nodes = {node['id']: node for node in chain['nodes']}
        self.assertEqual(nodes['source:main.tex']['source_path'], 'main.tex')
        self.assertEqual(nodes['finding:F2']['evidence_status'], 'unbound')
        self.assertEqual(chain['counts']['unbound'], 1)

    def test_recheck_and_timeline_come_from_real_history(self):
        chain = build_evidence_chain(session())
        self.assertEqual(chain['recheck']['changed_roles'], ['data'])
        self.assertEqual(chain['recheck']['retained_roles'], ['statistics', 'scope', 'references', 'ledger'])
        self.assertEqual([item['version'] for item in chain['timeline'] if item['kind'] == 'review'], [1, 2])

    def test_projection_does_not_mutate_session_and_handles_empty_attachments(self):
        value = session()
        before = copy.deepcopy(value)
        build_evidence_chain(value)
        self.assertEqual(value, before)
        empty = {'review': {'version': 1, 'input_snapshot': {'manuscript': {'paragraphs': []}}, 'findings': []},
                 'history': [], 'semantic': None, 'triage': []}
        chain = build_evidence_chain(empty)
        self.assertEqual(chain['counts']['model'], 0)
        self.assertEqual(chain['counts']['unbound'], 0)

    def test_forged_model_quote_is_unbound_and_never_replaces_source_text(self):
        value = session()
        value['semantic']['findings'][0]['quote'] = '这段模型引文不在原稿中'
        chain = build_evidence_chain(value)
        candidate = next(node for node in chain['nodes'] if node['id'] == 'candidate:C1')
        paragraph = next(node for node in chain['nodes'] if node['id'] == 'paragraph:p1')
        self.assertEqual(candidate['evidence_status'], 'unbound')
        self.assertEqual(paragraph['quote'], '第一段')


if __name__ == '__main__':
    unittest.main()
