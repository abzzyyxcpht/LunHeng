"""Facts precede generation and bind both review stages and final projections."""
import asyncio
import copy
import importlib.util
import json
import unittest
from unittest.mock import Mock, patch

from prototype.computed_facts import compute_facts, computed_facts_digest
from prototype.engine import digest
from prototype.quality_review import apply_quality, review_with_quality
from prototype.semantic_review import review_semantics
from prototype.tests.test_computed_facts import twelve_rows
from prototype.tests.test_quality import quality_response
from prototype.tests.test_semantic_v3 import candidate, response
from prototype.triage import validate_semantic_binding


class SemanticV4Tests(unittest.TestCase):
    def setUp(self):
        self.doc = twelve_rows()
        self.item = candidate(self.doc, fact_ids=['accuracy', 'accuracy.reported_comparison'])

    def primary(self):
        return review_semantics(self.doc, client=Mock(return_value=response([self.item])))

    def result(self):
        primary = self.primary()
        self.assertEqual(len(primary['findings']), 1)
        return apply_quality(primary, self.doc, client=Mock(return_value=quality_response([
            {'candidate_id': primary['findings'][0]['id'], 'verdict': 'keep', 'reason': 'Offline fixture.'}])))

    def test_generation_gets_computed_counts_before_model_call(self):
        client = Mock(return_value=response([self.item]))
        result = review_semantics(self.doc, client=client)
        payload = json.loads(client.call_args.args[1])
        self.assertIn('computed_facts', payload)
        self.assertEqual(payload['computed_facts'], computed_facts_digest(compute_facts(self.doc)))
        self.assertEqual(payload['computed_facts']['facts'][0]['exact_fraction'], '8/12')
        self.assertEqual(result['schema_version'], 'lunheng.semantic.v4')
        self.assertEqual(result['computed_facts'], compute_facts(self.doc))
        self.assertEqual(result['review_input_hash'], digest(payload))
        self.assertEqual(result['findings'][0]['fact_ids'], self.item['fact_ids'])
        self.assertEqual(result['findings'][0]['facts_hash'], result['facts_hash'])

    def test_quality_gets_same_facts_and_freezes_caller_owned_input(self):
        original = copy.deepcopy(self.doc)
        def generate(*_):
            self.doc['experiment']['test_rows'][0]['y_pred'] = 1
            return response([self.item])
        seen = []
        def assess(_, user):
            data = json.loads(user)
            seen.append(data)
            return quality_response([{'candidate_id': data['candidates'][0]['id'], 'verdict': 'keep', 'reason': 'Fixture.'}])
        result = review_with_quality(self.doc, client=generate, quality_client=assess)
        self.assertEqual(result['quality']['status'], 'completed')
        self.assertEqual(seen[0]['document'], original)
        self.assertEqual(seen[0]['computed_facts'], computed_facts_digest(compute_facts(original)))
        self.assertEqual(result['quality']['facts_hash'], result['facts_hash'])

    def test_unknown_duplicate_oversized_or_wrong_type_fact_ids_are_rejected(self):
        for ids in (['unknown'], ['accuracy', 'accuracy'], ['accuracy'] * 7, 'accuracy', [7]):
            with self.subTest(ids=ids):
                result = review_semantics(self.doc, client=Mock(return_value=response([{**self.item, 'fact_ids': ids}])))
                self.assertEqual(result['findings'], [])
                self.assertEqual(result['rejected_findings'][0]['code'], 'invalid_fact_ids')

    def test_facts_are_bound_into_candidate_hash_and_identity(self):
        first = self.primary()
        self.assertEqual(len(first['findings']), 1)
        second = review_semantics(self.doc, client=Mock(return_value=response([{**self.item, 'fact_ids': []}])))
        self.assertNotEqual(first['findings'][0]['id'], second['findings'][0]['id'])
        self.assertNotEqual(first['findings'][0]['source_candidate_hash'], second['findings'][0]['source_candidate_hash'])

    def test_current_live_schema_requires_fact_ids_but_legacy_injection_is_supported(self):
        legacy = candidate(self.doc)
        with patch('prototype.semantic_review.call_model', return_value=response([legacy])):
            live = review_semantics(self.doc)
        self.assertEqual(live['findings'], [])
        replay = review_semantics(self.doc, client=Mock(return_value=response([legacy])))
        self.assertEqual(replay['findings'][0]['fact_ids'], [])
        with patch('prototype.semantic_review.call_model', return_value=response([self.item])):
            current = review_semantics(self.doc)
        self.assertEqual(len(current['findings']), 1)

    def test_altered_facts_block_quality_even_with_recomputed_hash(self):
        primary = self.primary()
        self.assertIn('computed_facts', primary)
        primary['computed_facts']['facts'][0]['correct_count'] = 10
        bundle = primary['computed_facts']
        bundle['facts_hash'] = digest({k: v for k, v in bundle.items() if k != 'facts_hash'})
        primary['facts_hash'] = bundle['facts_hash']
        client = Mock()
        result = apply_quality(primary, self.doc, client=client)
        client.assert_not_called()
        self.assertEqual(result['quality']['status'], 'failed')

    def test_erased_primary_candidates_are_rejected_before_quality_skip(self):
        primary = self.primary()
        primary['findings'] = []
        result = apply_quality(primary, self.doc, client=Mock())
        self.assertEqual(result['quality']['status'], 'failed')
        self.assertEqual(result['quality']['error']['code'], 'candidate_mismatch')

    def test_real_default_rejected_legacy_output_remains_a_valid_empty_archive(self):
        with patch('prototype.semantic_review.call_model', return_value=response([candidate(self.doc)])):
            primary = review_semantics(self.doc)
        self.assertEqual(primary['findings'], [])
        result = apply_quality(primary, self.doc, client=Mock())
        self.assertEqual(result['quality']['status'], 'skipped')
        validate_semantic_binding(self.doc, result, [])

    def test_invalid_declared_page_scope_is_rejected_before_any_model_call(self):
        self.doc['review_scope'] = {'kind': 'pdf-page-range'}
        client = Mock(return_value=response([]))
        with self.assertRaises(ValueError):
            review_semantics(self.doc, client=client)
        client.assert_not_called()

    def test_v4_facts_and_fact_references_cannot_be_forged_at_save(self):
        result = self.result()
        validate_semantic_binding(self.doc, result, [])
        for field in ('facts_hash', 'computed_facts', 'schema_version'):
            forged = copy.deepcopy(result)
            forged.pop(field)
            with self.subTest(field=field), self.assertRaises(ValueError):
                validate_semantic_binding(self.doc, forged, [])
        forged = copy.deepcopy(result)
        forged['generated_findings'][0]['fact_ids'] = ['unknown']
        generated = forged['generated_findings'][0]
        generated['source_candidate_hash'] = digest({k: v for k, v in generated.items() if k != 'source_candidate_hash'})
        forged['quality']['candidates_hash'] = digest(forged['generated_findings'])
        forged['findings'][0].update(generated)
        with self.assertRaises(ValueError):
            validate_semantic_binding(self.doc, forged, [])

    def test_v3_archival_snapshot_retains_old_two_field_hash(self):
        # Construct the documented V3 archive shape using exact legacy fields.
        legacy = review_semantics(self.doc, client=Mock(return_value=response([candidate(self.doc)])))
        legacy['schema_version'] = 'lunheng.semantic.v3'
        legacy.pop('computed_facts', None)
        legacy.pop('facts_hash', None)
        for finding in legacy['findings']:
            finding.pop('fact_ids', None)
            finding.pop('facts_hash', None)
            finding['source_candidate_hash'] = digest({k: v for k, v in finding.items() if k != 'source_candidate_hash'})
        legacy['review_input_hash'] = digest({'document': self.doc, 'reference_checks': []})
        assessed = apply_quality(legacy, self.doc, client=Mock(return_value=quality_response([
            {'candidate_id': legacy['findings'][0]['id'], 'verdict': 'keep', 'reason': 'Legacy fixture.'}])))
        self.assertEqual(assessed['quality']['status'], 'completed')
        validate_semantic_binding(self.doc, assessed, [])

    @unittest.skipUnless(importlib.util.find_spec('openjiuwen'), 'Optional SDK absent')
    def test_real_workflow_runs_facts_before_generation_and_necessity(self):
        from prototype.jiuwen_semantic import run_semantic
        def assess(_, user):
            data = json.loads(user)
            return quality_response([{'candidate_id': data['candidates'][0]['id'], 'verdict': 'keep', 'reason': 'Fixture.'}])
        result = asyncio.run(run_semantic(self.doc, client=Mock(return_value=response([self.item])), quality_client=assess))
        self.assertEqual([item['component'] for item in result['orchestration']['trace']],
                         ['computed_facts', 'semantic_reviewer', 'necessity_reviewer'])
        self.assertEqual(result['orchestration']['trace'][0]['facts_hash'], result['facts_hash'])
        self.assertEqual(result['quality']['status'], 'completed')


if __name__ == '__main__':
    unittest.main()
