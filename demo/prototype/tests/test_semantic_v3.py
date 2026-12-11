"""V3 evidence validation; all model responses are offline fixtures."""
import copy
import hashlib
import json
import unittest
from unittest.mock import Mock

from prototype.engine import sample_input
from prototype import semantic_review as semantic


def candidate(doc, **changes):
    primary = doc['manuscript']['paragraphs'][3]
    context = doc['manuscript']['paragraphs'][0]
    return {'title': '结论的适用范围', 'severity': 'medium', 'paragraph_id': primary['id'],
            'quote': primary['text'], 'reason': '需核对结论范围与研究范围。',
            'suggested_action': '据已提供材料限定结论。', 'category': 'claim_scope',
            'basis': 'material_gap', 'evidence': [
                {'paragraph_id': primary['id'], 'quote': primary['text'], 'role': 'claim'},
                {'paragraph_id': context['id'], 'quote': context['text'], 'role': 'context'}], **changes}


def response(findings, **extra):
    return {'text': json.dumps({'findings': findings, 'limitations': []}, ensure_ascii=False),
            'model': 'OFFLINE-V3', 'usage': {'input_tokens': 10, 'output_tokens': 20},
            'elapsed_ms': 11, 'request_id': 'offline-primary', 'stop_reason': 'end_turn', **extra}


class SemanticV3Tests(unittest.TestCase):
    def setUp(self):
        self.doc = sample_input()

    def review(self, finding):
        return semantic.review_semantics(self.doc, client=Mock(return_value=response([finding])))

    def test_every_evidence_item_has_exact_source_and_quote_hashes(self):
        item = candidate(self.doc)
        result = self.review(item)
        self.assertEqual(len(result['findings']), 1)
        finding = result['findings'][0]
        self.assertEqual(result['schema_version'], 'lunheng.semantic.v4')
        self.assertEqual(finding['basis'], 'material_gap')
        self.assertEqual(len(finding['anchors']), 2)
        for original, evidence in zip(item['evidence'], finding['evidence']):
            self.assertEqual(evidence['quote'], original['quote'])
            self.assertEqual(evidence['source_anchor']['quote_hash'], hashlib.sha256(original['quote'].encode()).hexdigest())
            paragraph = next(p for p in self.doc['manuscript']['paragraphs'] if p['id'] == original['paragraph_id'])
            self.assertEqual(evidence['source_anchor']['content_hash'], hashlib.sha256(paragraph['text'].encode()).hexdigest())
        self.assertEqual(len(finding['source_candidate_hash']), 64)

    def test_nonprimary_quote_is_not_fuzzily_repaired(self):
        item = candidate(self.doc)
        item['evidence'][1]['quote'] += '这段文字不存在'
        result = self.review(item)
        self.assertEqual(result['findings'], [])
        self.assertEqual(result['rejected_findings'][0]['code'], 'quote_not_found')

    def test_every_evidence_paragraph_must_exist(self):
        item = candidate(self.doc)
        item['evidence'][1]['paragraph_id'] = 'not-a-paragraph'
        result = self.review(item)
        self.assertEqual(result['rejected_findings'][0]['code'], 'unknown_paragraph')

    def test_primary_quote_must_be_in_evidence(self):
        item = candidate(self.doc)
        item['evidence'] = item['evidence'][1:]
        result = self.review(item)
        self.assertEqual(result['rejected_findings'][0]['code'], 'primary_evidence_missing')

    def test_invalid_evidence_schema_and_basis_rejected(self):
        original = candidate(self.doc)
        variants = [dict(original, evidence=[]), dict(original, evidence=original['evidence'] * 3),
                    dict(original, basis='verified'), dict(original, evidence='text'),
                    dict(original, evidence=[dict(original['evidence'][0], role='verified')]),
                    dict(original, evidence=[dict(original['evidence'][0], quote='太短')]),
                    dict(original, evidence=[dict(original['evidence'][0], status='resolved')])]
        for item in variants:
            with self.subTest(item=item):
                self.assertEqual(self.review(item)['findings'], [])

    def test_partial_v3_schema_cannot_fall_back_to_v2(self):
        item = candidate(self.doc)
        del item['basis']
        self.assertEqual(self.review(item)['findings'], [])

    def test_v2_replay_gets_primary_evidence_and_default_basis(self):
        item = candidate(self.doc)
        del item['basis'], item['evidence']
        finding = self.review(item)['findings'][0]
        self.assertEqual(finding['basis'], 'material_gap')
        self.assertEqual(len(finding['evidence']), 1)
        self.assertEqual(finding['evidence'][0]['role'], 'claim')
        self.assertEqual(finding['quote'], item['quote'])

    def test_stable_id_depends_on_all_evidence_sources(self):
        item = candidate(self.doc)
        first = self.review(item)['findings'][0]
        self.doc['manuscript']['paragraphs'][0]['text'] += '范围补充声明。'
        second = self.review(item)['findings'][0]
        self.assertNotEqual(first['id'], second['id'])
        self.assertNotEqual(first['source_candidate_hash'], second['source_candidate_hash'])

    def test_evidence_order_does_not_change_stable_identity(self):
        item = candidate(self.doc)
        first = self.review(item)['findings'][0]
        item['evidence'].reverse()
        second = self.review(item)['findings'][0]
        self.assertEqual(first['id'], second['id'])

    def test_direct_conflict_stays_an_unverified_model_assertion(self):
        result = self.review(candidate(self.doc, basis='direct_conflict'))
        self.assertEqual(result['findings'][0]['status'], 'candidate')
        self.assertTrue(any('direct_conflict' in value and '模型' in value for value in result['limitations']))

    def test_prompt_requires_v3_context_and_avoids_redundant_requests(self):
        client = Mock(return_value=response([]))
        semantic.review_semantics(self.doc, client=client)
        system = client.call_args.args[0]
        self.assertIn('basis', system)
        self.assertIn('counterevidence', system)
        self.assertIn('已说明', system)
        self.assertIn('负对照', system)
        self.assertIn('可选', system)


if __name__ == '__main__':
    unittest.main()
