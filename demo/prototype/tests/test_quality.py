"""Independent necessity decisions never become new findings or ground truth."""
import asyncio
import copy
import importlib
import importlib.util
import json
import unittest
from unittest.mock import Mock, patch

from prototype.engine import digest, sample_input
from prototype.model_adapter import ModelError
from prototype.semantic_review import review_semantics
from prototype.tests.test_semantic_v3 import candidate, response


def quality_response(decisions, **extra):
    return {'text': json.dumps({'decisions': decisions}, ensure_ascii=False), 'model': 'OFFLINE-QUALITY',
            'usage': {'input_tokens': 30, 'output_tokens': 40}, 'elapsed_ms': 17,
            'request_id': 'offline-quality', 'stop_reason': 'end_turn', **extra}


class QualityTests(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(importlib.util.find_spec('prototype.quality_review'), 'Independent necessity review is missing')
        self.quality = importlib.import_module('prototype.quality_review')
        self.doc = sample_input()
        self.items = [candidate(self.doc, category=category) for category in ('claim_scope', 'methods', 'reporting')]
        self.primary = review_semantics(self.doc, client=Mock(return_value=response(self.items)))
        self.ids = [item['id'] for item in self.primary['findings']]

    def decisions(self, verdicts=('keep', 'downgrade', 'abstain')):
        return [{'candidate_id': ident, 'verdict': verdict, 'reason': '依据完整材料复核必要性。'}
                for ident, verdict in zip(self.ids, verdicts)]

    def test_decisions_preserve_primary_output_and_source_candidate_hashes(self):
        before = copy.deepcopy(self.primary)
        result = self.quality.apply_quality(self.primary, self.doc, client=Mock(return_value=quality_response(self.decisions())))
        self.assertEqual(self.primary, before)
        self.assertEqual(result['generated_findings'], before['findings'])
        self.assertEqual(result['model_output_text'], before['model_output_text'])
        self.assertEqual(len(result['findings']), 2)
        self.assertEqual(len(result['withheld_findings']), 1)
        self.assertEqual(result['findings'][0]['assessment'], 'keep')
        downgraded = result['findings'][1]
        self.assertEqual(downgraded['basis'], 'optional_suggestion')
        self.assertEqual(downgraded['original_basis'], 'material_gap')
        self.assertEqual(downgraded['source_candidate_hash'], before['findings'][1]['source_candidate_hash'])
        self.assertEqual(downgraded['evidence'], before['findings'][1]['evidence'])
        self.assertEqual(result['withheld_findings'][0]['assessment'], 'abstain')
        self.assertTrue(result['rule_tickets_unchanged'])

    def test_total_usage_and_time_keep_stage_breakdown(self):
        result = self.quality.apply_quality(self.primary, self.doc, client=Mock(return_value=quality_response(self.decisions())))
        self.assertEqual(result['usage'], {'input_tokens': 10, 'output_tokens': 20})
        self.assertEqual(result['quality']['usage'], {'input_tokens': 30, 'output_tokens': 40})
        self.assertEqual(result['total_usage'], {'input_tokens': 40, 'output_tokens': 60})
        self.assertEqual(result['total_elapsed_ms'], 28)
        self.assertEqual(result['quality']['status'], 'completed')

    def test_duplicate_missing_unknown_and_extended_decisions_fail_closed(self):
        good = self.decisions()
        invalid = [good[:-1], good + [good[0]], good[:2] + [{**good[2], 'candidate_id': 'unknown'}],
                   [{**good[0], 'quote': '不能添加引文'}, *good[1:]],
                   [{**good[0], 'verdict': 'verified'}, *good[1:]],
                   [{**good[0], 'reason': ''}, *good[1:]]]
        for decisions in invalid:
            with self.subTest(decisions=decisions):
                result = self.quality.apply_quality(self.primary, self.doc, client=Mock(return_value=quality_response(decisions)))
                self.assertEqual(result['quality']['status'], 'failed')
                self.assertEqual(result['quality']['decisions'], [])
                self.assertEqual(result['status'], 'partial')
                self.assertEqual([f['assessment'] for f in result['findings']], ['unassessed'] * 3)
                self.assertEqual(result['withheld_findings'], [])

    def test_invalid_json_and_truncated_output_keep_attempt_metadata(self):
        for extra in ({'text': '{broken'}, {'stop_reason': 'max_tokens'},
                      {'text': '{"decisions": [], "decisions": []}'}):
            with self.subTest(extra=extra):
                output = quality_response(self.decisions(), **extra)
                client = Mock(return_value=output)
                result = self.quality.apply_quality(self.primary, self.doc, client=client)
                self.assertEqual(client.call_count, 1)
                self.assertEqual(result['quality']['status'], 'failed')
                self.assertEqual(result['quality']['model_output_text'], output['text'])
                self.assertEqual(result['quality']['usage'], output['usage'])
                self.assertEqual(result['total_usage']['output_tokens'], 60)

    def test_exception_text_is_not_exposed_or_retried(self):
        for exc in (RuntimeError('SECRET_REQUEST'), ModelError('timeout', 'SECRET_REQUEST', usage={'input_tokens': 5}, elapsed_ms=7)):
            with self.subTest(exception=type(exc).__name__):
                client = Mock(side_effect=exc)
                result = self.quality.apply_quality(self.primary, self.doc, client=client)
                self.assertEqual(client.call_count, 1)
                self.assertEqual(result['quality']['status'], 'failed')
                self.assertNotIn('SECRET_REQUEST', json.dumps(result))
                if isinstance(exc, ModelError):
                    self.assertEqual(result['total_usage']['input_tokens'], 15)
                    self.assertEqual(result['quality']['error']['code'], 'timeout')

    def test_empty_output_preserves_reported_latency(self):
        result = self.quality.apply_quality(self.primary, self.doc,
            client=Mock(return_value=quality_response([], text='', elapsed_ms=912)))
        self.assertEqual(result['quality']['status'], 'failed')
        self.assertEqual(result['quality']['elapsed_ms'], 912)
        self.assertEqual(result['total_elapsed_ms'], 923)

    def test_mutated_candidate_blocks_quality_call(self):
        self.primary['findings'][0]['reason'] = '此问题被外部篡改了。'
        client = Mock(return_value=quality_response(self.decisions()))
        result = self.quality.apply_quality(self.primary, self.doc, client=client)
        client.assert_not_called()
        self.assertEqual(result['quality']['status'], 'failed')
        self.assertEqual(result['quality']['error']['code'], 'candidate_mismatch')

    def test_output_limit_is_not_silently_truncated_or_accepted(self):
        output = quality_response(self.decisions())
        with patch.object(self.quality, 'MAX_OUTPUT_CHARS', 20):
            result = self.quality.apply_quality(self.primary, self.doc, client=Mock(return_value=output))
        self.assertEqual(result['quality']['status'], 'failed')
        self.assertEqual(result['quality']['error']['code'], 'output_limit')
        self.assertIsNone(result['quality']['model_output_text'])
        self.assertFalse(result['quality']['model_output_retained'])
        self.assertEqual(result['quality']['model_output_characters'], len(output['text']))
        self.assertEqual(len(result['quality']['model_output_sha256']), 64)

    def test_quality_input_limit_blocks_second_call(self):
        client = Mock(return_value=quality_response(self.decisions()))
        with patch.object(self.quality, 'MAX_PROMPT_CHARS', 20):
            result = self.quality.apply_quality(self.primary, self.doc, client=client)
        client.assert_not_called()
        self.assertEqual(result['quality']['error']['code'], 'input_limit')
        self.assertEqual(result['model_calls'], {'generation': 1, 'necessity': 0})

    def test_wrapper_freezes_input_before_client_mutation(self):
        original = copy.deepcopy(self.doc)
        def primary_client(*_):
            self.doc['manuscript']['paragraphs'][0]['text'] = 'Client has changed the original document.'
            return response(self.items)
        quality_client = Mock(return_value=quality_response(self.decisions()))
        result = self.quality.review_with_quality(self.doc, client=primary_client, quality_client=quality_client)
        self.assertEqual(result['quality']['status'], 'completed')
        self.assertEqual(json.loads(quality_client.call_args.args[1])['document'], original)

    def test_optional_candidate_stays_optional_when_kept(self):
        optional = candidate(self.doc, basis='optional_suggestion')
        primary = review_semantics(self.doc, client=Mock(return_value=response([optional])))
        decisions = [{'candidate_id': primary['findings'][0]['id'], 'verdict': 'keep', 'reason': '可选的改进建议。'}]
        result = self.quality.apply_quality(primary, self.doc, client=Mock(return_value=quality_response(decisions)))
        self.assertEqual(result['findings'][0]['basis'], 'optional_suggestion')
        self.assertEqual(result['findings'][0]['assessment'], 'keep')

    def test_no_candidates_skips_second_call_without_clean_bill(self):
        primary_client = Mock(return_value=response([]))
        quality_client = Mock(side_effect=AssertionError('Must not call'))
        result = self.quality.review_with_quality(self.doc, client=primary_client, quality_client=quality_client)
        quality_client.assert_not_called()
        self.assertEqual(result['quality']['status'], 'skipped')
        self.assertEqual(result['quality']['reason'], 'no_candidates')
        self.assertEqual(result['total_elapsed_ms'], 11)
        self.assertEqual(result['decision'], '需人工复核')

    def test_direct_mode_uses_distinct_prompts_and_complete_snapshot(self):
        primary_client = Mock(return_value=response(self.items))
        quality_client = Mock(return_value=quality_response(self.decisions()))
        checks = [{'status': 'metadata-only'}]
        result = self.quality.review_with_quality(self.doc, checks, client=primary_client, quality_client=quality_client)
        first_system, first_user = primary_client.call_args.args
        second_system, second_user = quality_client.call_args.args
        self.assertNotEqual(first_system, second_system)
        data = json.loads(second_user)
        self.assertEqual(data['document'], self.doc)
        self.assertEqual(data['reference_checks'], checks)
        self.assertEqual([c['id'] for c in data['candidates']], self.ids)
        self.assertIn('不能新增', second_system)
        self.assertIn('不可信', second_system)
        self.assertIn('已说明', second_system)
        self.assertEqual(result['quality']['status'], 'completed')

    def test_snapshot_mismatch_blocks_quality_model_call(self):
        self.doc['manuscript']['paragraphs'][0]['text'] += '修改后材料。'
        client = Mock(return_value=quality_response(self.decisions()))
        result = self.quality.apply_quality(self.primary, self.doc, client=client)
        client.assert_not_called()
        self.assertEqual(result['quality']['status'], 'failed')
        self.assertEqual(result['quality']['error']['code'], 'input_mismatch')

    def test_primary_failure_prevents_quality_call(self):
        quality_client = Mock()
        with self.assertRaises(ModelError):
            self.quality.review_with_quality(self.doc, client=Mock(side_effect=ModelError('timeout', 'safe')), quality_client=quality_client)
        quality_client.assert_not_called()

    def test_wrapper_reuses_injected_client_for_two_calls_by_default(self):
        client = Mock(side_effect=[response(self.items), quality_response(self.decisions())])
        result = self.quality.review_with_quality(self.doc, client=client)
        self.assertEqual(client.call_count, 2)
        self.assertEqual(result['quality']['status'], 'completed')

    @unittest.skipUnless(importlib.util.find_spec('openjiuwen'), 'Optional SDK is absent')
    def test_real_workflow_has_separate_generation_and_necessity_nodes(self):
        from prototype.jiuwen_semantic import run_semantic
        primary_client = Mock(return_value=response(self.items))
        quality_client = Mock(return_value=quality_response(self.decisions()))
        result = asyncio.run(run_semantic(self.doc, client=primary_client, quality_client=quality_client))
        self.assertEqual(result['quality']['status'], 'completed')
        self.assertEqual([t['component'] for t in result['orchestration']['trace']],
                         ['computed_facts', 'semantic_reviewer', 'necessity_reviewer'])
        self.assertEqual(primary_client.call_count, 1)
        self.assertEqual(quality_client.call_count, 1)

    @unittest.skipUnless(importlib.util.find_spec('openjiuwen'), 'Optional SDK is absent')
    def test_real_workflow_returns_captured_quality_failure(self):
        from prototype.jiuwen_semantic import run_semantic
        result = asyncio.run(run_semantic(self.doc, client=Mock(return_value=response(self.items)),
                            quality_client=Mock(side_effect=RuntimeError('SECRET_REQUEST'))))
        self.assertEqual(result['quality']['status'], 'failed')
        self.assertEqual(result['status'], 'partial')
        self.assertNotIn('SECRET_REQUEST', json.dumps(result))
        self.assertEqual(result['orchestration']['trace'][-1]['component'], 'necessity_reviewer')


if __name__ == '__main__':
    unittest.main()
