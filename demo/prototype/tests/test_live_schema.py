"""Patch the default adapter; production-path schema checks never call a network."""
import unittest
from unittest.mock import Mock, patch

from prototype.engine import sample_input
from prototype.semantic_review import review_semantics
from prototype.tests.test_semantic_v3 import candidate, response


class LiveSchemaTests(unittest.TestCase):
    def setUp(self):
        self.doc = sample_input()
        self.v3 = candidate(self.doc, fact_ids=[])
        self.v2 = {key: value for key, value in self.v3.items() if key not in ('basis', 'evidence', 'fact_ids')}

    def test_default_adapter_rejects_v2_and_retains_original_output(self):
        output = response([self.v2])
        with patch('prototype.semantic_review.call_model', return_value=output) as adapter:
            result = review_semantics(self.doc)
        adapter.assert_called_once()
        self.assertEqual(result['findings'], [])
        self.assertEqual(result['rejected_findings'][0]['code'], 'invalid_schema')
        self.assertEqual(result['model_output_text'], output['text'])

    def test_explicit_injected_client_preserves_legacy_replay(self):
        replay = Mock(return_value=response([self.v2]))
        with patch('prototype.semantic_review.call_model', side_effect=AssertionError('No live adapter expected')):
            result = review_semantics(self.doc, client=replay)
        replay.assert_called_once()
        self.assertEqual(len(result['findings']), 1)
        self.assertEqual(result['findings'][0]['basis'], 'material_gap')
        self.assertEqual(len(result['findings'][0]['evidence']), 1)

    def test_default_adapter_accepts_complete_v3(self):
        with patch('prototype.semantic_review.call_model', return_value=response([self.v3])) as adapter:
            result = review_semantics(self.doc)
        adapter.assert_called_once()
        self.assertEqual(len(result['findings']), 1)
        self.assertEqual(result['findings'][0]['basis'], self.v3['basis'])
        self.assertEqual(len(result['findings'][0]['evidence']), 2)

    def test_default_adapter_keeps_valid_v3_when_mixed_with_legacy(self):
        with patch('prototype.semantic_review.call_model', return_value=response([self.v2, self.v3])):
            result = review_semantics(self.doc)
        self.assertEqual(len(result['findings']), 1)
        self.assertEqual(len(result['findings'][0]['evidence']), 2)
        self.assertEqual(result['rejected_findings'][0]['index'], 0)
        self.assertEqual(result['rejected_findings'][0]['code'], 'invalid_schema')


if __name__ == '__main__':
    unittest.main()
