"""Offline extraction, exact source spans, replay and one-call HTTP job behavior."""
import copy
import json
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import Mock, patch

from prototype.claim_extraction import extract_claims, selected_paragraph, validate_claim_extraction, validate_claim_extractions
from prototype.engine import digest, validated_input_hash
from prototype.model_adapter import ModelError
from prototype.server import create_server


TEXT = '📎备注。方法 X 的现场准确率为 91.4%。队列包含 1,200 人。两组各有 12 人和 12 人。样本数为 8。样本数为 8。'
DOC = {'manuscript': {'title': 'Private title', 'paragraphs': [
    {'id': 'A', 'text': TEXT}, {'id': 'B', 'text': 'Private neighbouring paragraph'}]},
    'experiment': {'sites': ['Private experiment']}, 'references': [{'id': 'R', 'title': 'Private reference'}]}
FIRST = {'quote': '方法 X 的现场准确率为 91.4%。', 'value_text': '91.4%'}
SECOND = {'quote': '队列包含 1,200 人。', 'value_text': '1,200'}


def answer(proposals):
    return {'model': 'offline-test', 'text': json.dumps({'claims': proposals}, ensure_ascii=False),
            'stop_reason': 'end_turn'}


class ExtractionTests(unittest.TestCase):
    def test_only_selected_paragraph_sent_and_unicode_locations_replay(self):
        client = Mock(return_value=answer([FIRST, SECOND]))
        result = extract_claims(DOC, 'A', client)
        client.assert_called_once()
        self.assertEqual(json.loads(client.call_args.args[1]), {'paragraph_id': 'A', 'text': TEXT})
        self.assertNotIn('Private', str(client.call_args))
        self.assertEqual(result['input_hash'], digest(DOC))
        self.assertEqual(result['model'], 'offline-test')
        self.assertEqual(result['rejected_count'], 0)
        for p, claim in zip([FIRST, SECOND], result['claims'], strict=True):
            self.assertEqual(TEXT[claim['start']:claim['end']], p['quote'])
            self.assertEqual(TEXT[claim['value_start']:claim['value_end']], p['value_text'])
        self.assertEqual(result['claims'][0]['start'], TEXT.index(FIRST['quote']))
        self.assertEqual(validate_claim_extraction(DOC, result), result)

    def test_partial_numbers_fabrications_repeated_quotes_and_duplicate_candidates(self):
        candidates = [FIRST, dict(FIRST, value_text='1.4%'), dict(FIRST, value_text='93%'),
                      {'quote': '样本数为 8。', 'value_text': '8'}, {'quote': '新发现 30。', 'value_text': '30'},
                      {'quote': '两组各有 12 人和 12 人。', 'value_text': '12'}, dict(FIRST, value_text='方法'),
                      FIRST, {'unexpected': 'do not retain this'}, None]
        result = extract_claims(DOC, 'A', Mock(return_value=answer(candidates)))
        self.assertEqual(len(result['claims']), 1)
        self.assertEqual(result['rejected_count'], 9)
        reasons = ['value_missing', 'value_missing', 'quote_ambiguous', 'quote_missing', 'value_ambiguous',
                   'not_number', 'duplicate', 'invalid_candidate', 'invalid_candidate']
        self.assertEqual(result['rejected'], [{'index': i, 'reason': reason} for i, reason in enumerate(reasons, 2)])
        self.assertNotIn('do not retain this', str(result))
        validate_claim_extraction(DOC, result)

    def test_stale_or_resealed_invalid_offsets_cannot_be_imported(self):
        result = extract_claims(DOC, 'A', Mock(return_value=answer([FIRST])))
        changed = copy.deepcopy(DOC)
        changed['experiment']['sites'] = ['different']
        with self.assertRaises(ValueError):
            validate_claim_extraction(changed, result)
        for change in [lambda r: r['claims'][0].update(value_start=0), lambda r: r.update(rejected_count=True),
                       lambda r: r.update(paragraph_id='B'), lambda r: r['proposals'][0].update(value_text='3')]:
            tampered = copy.deepcopy(result)
            change(tampered)
            tampered['result_hash'] = digest({k: v for k, v in tampered.items() if k != 'result_hash'})
            with self.assertRaises(ValueError):
                validate_claim_extraction(DOC, tampered)

    def test_batch_replay_checks_the_material_once_and_each_result_independently(self):
        client = Mock(return_value=answer([]))
        items = [extract_claims(DOC, pid, client) for pid in ('B', 'A')]
        with patch('prototype.claim_extraction.validated_input_hash', wraps=validated_input_hash) as full_check:
            self.assertEqual(validate_claim_extractions(DOC, items), items)
            full_check.assert_called_once_with(DOC)
        with self.assertRaisesRegex(ValueError, '同一段落'):
            validate_claim_extractions(DOC, [items[1], items[1]])
        items[1]['rejected_count'] = 3
        with self.assertRaisesRegex(ValueError, '不一致'):
            validate_claim_extractions(DOC, items)

    def test_readable_paragraphs_and_character_budget(self):
        client = Mock(return_value=answer([]))
        paper = copy.deepcopy(DOC)
        first = paper['manuscript']['paragraphs'][0]
        for text, kind in [(TEXT, 'heading'), (TEXT, 'reference'), (TEXT, 'code'), ('# Title', None),
                           (' Private title ', None), (' ', None), ('🚩' * 6001, None)]:
            first.update(text=text, kind=kind)
            with self.subTest(kind=kind, length=len(text)), self.assertRaises(ValueError):
                extract_claims(paper, 'A', client)
        for pid in ['absent', 'x' * 129, None]:
            with self.assertRaises(ValueError):
                extract_claims(DOC, pid, client)
        client.assert_not_called()
        first.update(text='🚩' * 6000, kind='caption')
        self.assertEqual(len(selected_paragraph(paper, 'A')), 6000)
        self.assertEqual(extract_claims(paper, 'A', client)['claims'], [])

    def test_bad_model_envelope_and_network_error_never_retry(self):
        for raw in ('junk', '{"claims":[], "claims":[]}', '{"claims": [{"quote":NaN}]}',
                    '{"claims":"oops"}', json.dumps({'claims': [FIRST] * 21}), ' ' * 30001):
            client = Mock(return_value={**answer([]), 'text': raw})
            with self.assertRaises(ModelError) as error:
                extract_claims(DOC, 'A', client)
            self.assertEqual(error.exception.code, 'invalid_claim_output')
            client.assert_called_once()
        client = Mock(side_effect=ModelError('timeout', 'synthetic service timeout'))
        with self.assertRaises(ModelError) as error:
            extract_claims(DOC, 'A', client)
        self.assertEqual(error.exception.code, 'timeout')
        client.assert_called_once()


class ExtractionHTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.server = create_server(0, db_path=Path(cls.temp.name) / 'session.sqlite3')
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.url = f'http://127.0.0.1:{cls.server.server_port}'

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()
        cls.temp.cleanup()

    def request(self, route, data=None):
        body = json.dumps(data).encode() if data is not None else None
        request = urllib.request.Request(self.url + route, data=body, headers={'Content-Type': 'application/json'})
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, json.load(response)
        except urllib.error.HTTPError as error:
            return error.code, json.load(error)

    def test_consent_and_configuration_gate_before_queueing(self):
        params = {'input': DOC, 'paragraph_id': 'A', 'consent': True}
        with patch.object(self.server.jobs, 'submit') as queue, patch('prototype.model_adapter.model_status') as config:
            for bad in ({'consent': False}, {'consent': 1}, {'other': 'ignored?'}, {'paragraph_id': 'missing'}):
                self.assertEqual(self.request('/api/claim-extraction', {**params, **bad})[0], 400)
            config.assert_not_called()
            config.return_value = {'configured': False}
            self.assertEqual(self.request('/api/claim-extraction', params)[0], 409)
            queue.assert_not_called()

    def test_real_job_with_fake_provider_completes_or_fails_cleanly(self):
        for reply, state in [(answer([FIRST]), 'completed'), ({**answer([]), 'text': 'private raw text'}, 'failed')]:
            with patch('prototype.model_adapter.model_status', return_value={'configured': True}), \
                    patch('prototype.claim_extraction.call_model', return_value=reply) as model:
                status, job = self.request('/api/claim-extraction', {'input': DOC, 'paragraph_id': 'A', 'consent': True})
                self.assertEqual(status, 202)
                deadline = time.monotonic() + 4
                while time.monotonic() < deadline:
                    _, progress = self.request('/api/jobs/' + job['job_id'])
                    if progress['state'] in ('completed', 'failed'):
                        break
                    time.sleep(.01)
                self.assertEqual(progress['state'], state)
                model.assert_called_once()
            if state == 'completed':
                validate_claim_extraction(DOC, progress['result'])
            else:
                self.assertNotIn('private raw text', str(progress))
                self.assertEqual(progress['error_code'], 'invalid_claim_output')
