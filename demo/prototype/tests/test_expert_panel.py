"""The expert panel keeps blind review, the span gate, and adjudication separate."""
import copy
import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch

from prototype import expert_panel
from prototype.engine import digest, sample_input
from prototype.expert_panel import (ROLES, SCHEMA_VERSION, ExpertPanelError, replay,
                                    run_expert_panel, verify_envelope)

P1_QUOTE = '不存在真实训练或医疗应用结论'
P2_QUOTE = '另取 8 条记录作为独立测试集，两个集合互不重叠'
P3_QUOTE = '表 1 显示测试准确率达到 95%'
P4_QUOTE = '我们认为该方法对所有来源的数据均普遍适用'
NOT_IN_MANUSCRIPT = '测试准确率稳定在 99% 以上'


def blind_finding(quote, paragraph_id, title, severity='high', reason='可检查的证据缺口。',
                  suggested_action='补证或限定主张。', fact_ids=None):
    """One strict blind-round candidate."""
    return {'title': title, 'severity': severity, 'paragraph_id': paragraph_id, 'quote': quote,
            'reason': reason, 'suggested_action': suggested_action, 'fact_ids': list(fact_ids or [])}


def blind_text(findings, limitations=None):
    return json.dumps({'findings': list(findings),
                       'limitations': list(limitations or ['离线夹具边界说明。'])}, ensure_ascii=False)


def cross_text(responses, self_defense, limitations=None):
    return json.dumps({'responses': list(responses), 'self_defense': list(self_defense),
                       'limitations': list(limitations or [])}, ensure_ascii=False)


def cross_with(verdicts=None, reason='离线夹具裁定。', self_reason='离线夹具自辩。', omit_refs=None):
    """Build a cross-examination answer that reacts to the refs it was given."""
    def entry(_system, _user, payload):
        wanted = verdicts or {}
        responses = []
        for item in payload.get('items', []):
            if item.get('origin') != 'other' or (omit_refs and item['ref'] in omit_refs):
                continue
            responses.append({'ref': item['ref'], 'verdict': wanted.get(item['ref'], 'agree'),
                              'reason': f"{reason}{item['ref']}"})
        defense = [{'ref': item['ref'], 'reason': self_reason}
                   for item in payload.get('items', []) if item.get('origin') == 'self']
        return cross_text(responses, defense)
    return entry


def build_table(blind_by_role=None, cross_by_role=None):
    """Map every role id to its blind text and cross-examination callable."""
    table = {}
    for role in ROLES:
        entry = {}
        if blind_by_role and role['id'] in blind_by_role:
            entry['blind'] = blind_by_role[role['id']]
        if cross_by_role and role['id'] in cross_by_role:
            entry['cross_examination'] = cross_by_role[role['id']]
        table[role['id']] = entry
    return table


def fake_client(table=None, *, recorder=None, default=None, model='OFFLINE-PANEL'):
    """Offline panel client that records every prompt it receives.

    ``table`` maps a role id to a blind text, to a ``{round: text}`` mapping, or
    to a callable ``(system, user, payload)`` returning the text for that call.
    """
    calls = []

    def client(system, user):
        payload = json.loads(user)
        calls.append({'system': system, 'user': user, 'payload': payload})
        if recorder is not None:
            recorder.append(calls[-1])
        entry = (table or {}).get(payload.get('role_id'))
        text = None
        round_name = payload.get('panel_round')
        base_round = round_name.replace('_repair', '') if isinstance(round_name, str) else round_name
        if callable(entry):
            text = entry(system, user, payload)
        elif isinstance(entry, dict):
            text = entry.get(round_name)
            if text is None:
                # A repair request repeats the round's own answer unless the
                # fixture supplies a dedicated repair entry.
                text = entry.get(base_round)
            if callable(text):
                text = text(system, user, payload)
        elif isinstance(entry, str) and base_round == 'blind':
            text = entry
        if text is None and default is not None:
            text = default(system, user, payload) if callable(default) else default
        if text is None:
            if payload.get('panel_round') == 'cross_examination':
                text = cross_with()(system, user, payload)
            else:
                text = blind_text([])
        return {'text': text, 'model': model, 'usage': {'input_tokens': 120, 'output_tokens': 60},
                'elapsed_ms': 11, 'request_id': 'offline-panel', 'stop_reason': 'end_turn'}

    client.calls = calls
    return client


def one_role_each():
    """Four distinct opinions, one per role, on four different paragraphs."""
    return {
        'methodology': blind_text([blind_finding(P2_QUOTE, 'P2', '拆分说明不足以支撑独立性主张')]),
        'statistics': blind_text([blind_finding(P3_QUOTE, 'P3', '报告准确率缺少不确定性与样本量说明')]),
        'domain_scope': blind_text([blind_finding(P4_QUOTE, 'P4', '普遍适用主张超出样本覆盖')]),
        'reporting': blind_text([blind_finding(P1_QUOTE, 'P1', '缺少可复现所需的实验设置说明')]),
    }


class BlindRoundTests(unittest.TestCase):
    def setUp(self):
        self.doc = sample_input()
        self.recorder = []
        self.table = build_table(blind_by_role=one_role_each())
        self.client = fake_client(self.table, recorder=self.recorder)
        self.result = run_expert_panel(self.doc, client=self.client)

    def test_blind_prompt_contains_no_other_role_opinion(self):
        blind_calls = [call for call in self.recorder if call['payload']['panel_round'] == 'blind']
        self.assertEqual(len(blind_calls), len(ROLES))
        for call in blind_calls:
            payload = call['payload']
            self.assertNotIn('items', payload)
            for role in ROLES:
                if role['id'] == payload['role_id']:
                    continue
                with self.subTest(role=role['id'], reviewer=payload['role_id']):
                    self.assertNotIn(role['id'] + '专属意见', call['user'])
                    self.assertNotIn(self.table[role['id']]['blind'], call['user'])
                    self.assertNotIn('self_defense', call['user'])
                    self.assertNotIn('responses', call['user'])

    def test_blind_prompt_carries_document_and_computed_facts(self):
        for call in self.recorder:
            if call['payload']['panel_round'] != 'blind':
                continue
            payload = call['payload']
            self.assertEqual(payload['document'], self.doc)
            self.assertIn('accuracy', [fact['id'] for fact in payload['computed_facts']['facts']])
            self.assertEqual(payload['computed_facts']['facts_hash'], self.result['facts_hash'])

    def test_role_prompts_state_scope_limits_and_no_verdict_authority(self):
        for call in self.recorder:
            if call['payload']['panel_round'] != 'blind':
                continue
            role = call['payload']['role_id']
            with self.subTest(role=role):
                self.assertIn('【你只看】', call['system'])
                self.assertIn('【你不看】', call['system'])
                self.assertIn('【你无权做的事】', call['system'])
                self.assertIn('不能给出录用', call['system'])
                self.assertIn('本轮是盲审', call['system'])
                for other in ROLES:
                    if other['id'] == role:
                        continue
                    self.assertNotIn(other['id'], call['system'])

    def test_every_role_declares_a_distinct_mandate(self):
        mandates = [role['mandate'] for role in ROLES]
        self.assertEqual(len(set(mandates)), len(ROLES))
        for role in ROLES:
            self.assertTrue(role['focus'] and role['ignores'] and role['authority_limits'])


class SpanGateTests(unittest.TestCase):
    def setUp(self):
        self.doc = sample_input()

    def test_quote_outside_manuscript_is_rejected_and_never_corroborated(self):
        blind = one_role_each()
        blind['statistics'] = blind_text([blind_finding(NOT_IN_MANUSCRIPT, 'P3', '稿件中并不存在的准确率陈述')])
        result = run_expert_panel(self.doc, client=fake_client(build_table(blind_by_role=blind)))
        codes = [item['code'] for item in result['rejected']]
        self.assertIn('span_unbound', codes)
        self.assertEqual(len([item for item in result['rejected'] if item['code'] == 'span_unbound']), 1)
        unbound = [item for item in result['findings'] if item['status'] == 'span_unbound']
        self.assertEqual(len(unbound), 1)
        self.assertTrue(unbound[0]['rejected'])
        self.assertEqual(unbound[0]['rejection_code'], 'span_unbound')
        self.assertNotIn(NOT_IN_MANUSCRIPT,
                         [item['quote'] for item in result['findings'] if item['status'] == 'corroborated'])
        self.assertTrue([item for item in result['findings'] if item['status'] == 'corroborated'])

    def test_unknown_paragraph_short_quote_and_fact_id_are_rejected(self):
        blind = {'statistics': blind_text([
            blind_finding(P3_QUOTE, 'P9', '指向不存在段落'),
            blind_finding('短', 'P3', '引文过短'),
            blind_finding(P3_QUOTE, 'P3', '引用不存在的事实', fact_ids=['no.such.fact']),
        ])}
        result = run_expert_panel(self.doc, client=fake_client(build_table(blind_by_role=blind)))
        codes = sorted(item['code'] for item in result['rejected'])
        self.assertEqual(codes, ['invalid_fact_ids', 'quote_too_short', 'unknown_paragraph'])

    def test_duplicate_proposal_from_the_same_role_is_rejected(self):
        blind = {'methodology': blind_text([
            blind_finding(P2_QUOTE, 'P2', '同一条意见第一次'),
            blind_finding(P2_QUOTE, 'P2', '同一条意见第一次'),
        ])}
        result = run_expert_panel(self.doc, client=fake_client(build_table(blind_by_role=blind)))
        self.assertEqual([item['code'] for item in result['rejected']], ['duplicate_proposal'])
        self.assertEqual(len(result['findings']), 1)

    def test_two_distinct_opinions_on_one_quote_are_both_kept(self):
        blind = {'methodology': blind_text([
            blind_finding(P2_QUOTE, 'P2', '拆分说明不足以支撑独立性主张'),
            blind_finding(P2_QUOTE, 'P2', '划分规则未说明是否随机'),
        ])}
        result = run_expert_panel(self.doc, client=fake_client(build_table(blind_by_role=blind)))
        self.assertEqual(result['rejected'], [])
        finding = result['findings'][0]
        self.assertEqual(len(finding['proposals']), 2)
        self.assertEqual(finding['variant_titles'], ['拆分说明不足以支撑独立性主张', '划分规则未说明是否随机'])
        self.assertEqual(len(result['roles'][0]['blind']['findings']), 2)

    def test_span_unbound_opinion_is_never_cross_examined(self):
        blind = one_role_each()
        blind['statistics'] = blind_text([blind_finding(NOT_IN_MANUSCRIPT, 'P3', '不存在的引文')])
        recorder = []
        run_expert_panel(self.doc, client=fake_client(build_table(blind_by_role=blind), recorder=recorder))
        cross = [call for call in recorder if call['payload']['panel_round'] == 'cross_examination']
        refs = {item['ref'] for call in cross for item in call['payload']['items']}
        self.assertNotIn(NOT_IN_MANUSCRIPT, json.dumps([call['payload'] for call in cross], ensure_ascii=False))
        self.assertTrue(refs)


class CrossExaminationTests(unittest.TestCase):
    def setUp(self):
        self.doc = sample_input()

    def test_dispute_is_preserved_and_not_overturned_by_majority(self):
        blind = one_role_each()
        cross = {role['id']: cross_with() for role in ROLES}
        cross['reporting'] = cross_with({'R1': 'dispute'})
        result = run_expert_panel(self.doc, client=fake_client(build_table(blind, cross)))
        disputed = [item for item in result['findings'] if item['status'] == 'disputed']
        self.assertEqual(len(disputed), 1)
        self.assertEqual(disputed[0]['objecting_roles'], ['reporting'])
        self.assertGreaterEqual(len(disputed[0]['supporting_roles']), 3)
        self.assertEqual(len(result['disagreements']), 1)
        record = result['disagreements'][0]
        self.assertEqual(record['finding_id'], disputed[0]['id'])
        sides = {argument['side'] for argument in record['arguments']}
        self.assertEqual(sides, {'object', 'support'})
        self.assertTrue(any('dispute' in str(argument.get('verdict')) for argument in record['arguments']))
        self.assertIn('未做多数决合并', record['note'])

    def test_cross_exam_must_answer_every_other_opinion(self):
        blind = one_role_each()
        cross = {role['id']: cross_with() for role in ROLES}
        cross['domain_scope'] = cross_with(omit_refs={'R1'})
        result = run_expert_panel(self.doc, client=fake_client(build_table(blind, cross)))
        self.assertEqual(result['status'], 'partial')
        failed = [role for role in result['roles'] if role['id'] == 'domain_scope'][0]
        self.assertEqual(failed['cross_exam']['status'], 'failed')
        self.assertEqual(failed['cross_exam']['error']['code'], 'invalid_schema')
        self.assertEqual(failed['cross_exam']['responses'], [])
        self.assertEqual(result['roles'][0]['cross_exam']['status'], 'completed')

    def test_cross_exam_refs_are_anonymised_and_carry_only_the_role_category(self):
        recorder = []
        run_expert_panel(self.doc, client=fake_client(build_table(one_role_each()), recorder=recorder))
        cross = [call for call in recorder if call['payload']['panel_round'] == 'cross_examination']
        self.assertEqual(len(cross), len(ROLES))
        for call in cross:
            items = call['payload']['items']
            self.assertTrue(all(item['ref'].startswith('R') for item in items))
            self.assertTrue(all('origin' in item for item in items))
            for item in items:
                self.assertIn('category', item)
                self.assertNotIn('role_id', item)
                self.assertNotIn('name', item)
            others = [item for item in items if item['origin'] == 'other']
            self.assertTrue(others)

    def test_extend_counts_as_support_and_single_peer_upgrades_the_opinion(self):
        blind = {'methodology': blind_text([blind_finding(P2_QUOTE, 'P2', '拆分说明不足')])}
        cross = {role['id']: cross_with() for role in ROLES}
        cross['statistics'] = cross_with({'R1': 'extend'})
        result = run_expert_panel(self.doc, client=fake_client(build_table(blind, cross)))
        finding = [item for item in result['findings'] if item['status'] != 'span_unbound'][0]
        self.assertEqual(finding['status'], 'corroborated')
        self.assertIn('statistics', finding['peer_supporting_roles'])
        self.assertEqual(finding['objecting_roles'], [])
        verdicts = [item['verdict'] for item in finding['cross_exam']['responses']
                    if item['role'] == 'statistics']
        self.assertEqual(verdicts, ['extend'])


class AdjudicationTests(unittest.TestCase):
    def setUp(self):
        self.doc = sample_input()

    def test_two_independent_roles_on_one_quote_upgrade_to_corroborated(self):
        blind = {'methodology': blind_text([blind_finding(P2_QUOTE, 'P2', '拆分说明不足')]),
                 'statistics': blind_text([blind_finding(P2_QUOTE, 'P2', '拆分说明不足')])}
        result = run_expert_panel(self.doc, client=fake_client(build_table(blind)))
        finding = [item for item in result['findings'] if item['status'] != 'span_unbound'][0]
        self.assertEqual(finding['status'], 'corroborated')
        self.assertEqual(finding['author_roles'], ['methodology', 'statistics'])
        self.assertEqual(len(finding['proposals']), 2)
        self.assertEqual(finding['evidence'][0]['source_anchor']['bound'], True)
        self.assertEqual(len(finding['evidence'][0]['source_anchor']['content_hash']), 64)
        self.assertEqual(len(finding['evidence'][0]['source_anchor']['quote_hash']), 64)

    def test_different_titles_on_one_quote_are_kept_as_variants_of_one_location(self):
        blind = {'methodology': blind_text([blind_finding(P2_QUOTE, 'P2', '拆分说明不足')]),
                 'statistics': blind_text([blind_finding(P2_QUOTE, 'P2', '缺少划分随机性说明')])}
        result = run_expert_panel(self.doc, client=fake_client(build_table(blind)))
        merged = [item for item in result['findings'] if item['status'] != 'span_unbound']
        self.assertEqual(len(merged), 1)
        finding = merged[0]
        self.assertEqual(finding['author_roles'], ['methodology', 'statistics'])
        self.assertEqual(len(finding['proposals']), 2)
        self.assertEqual(finding['variant_titles'], ['拆分说明不足', '缺少划分随机性说明'])
        self.assertEqual(finding['title'], '拆分说明不足')

    def test_single_source_is_flagged_for_human_confirmation(self):
        # Peers never delivered a cross-examination verdict, so no peer endorsed it.
        blind = {'methodology': blind_text([blind_finding(P2_QUOTE, 'P2', '拆分说明不足')])}
        cross = {role['id']: (lambda *_args: '{broken') for role in ROLES if role['id'] != 'methodology'}
        result = run_expert_panel(self.doc, client=fake_client(build_table(blind, cross)))
        finding = [item for item in result['findings'] if item['status'] != 'span_unbound'][0]
        self.assertEqual(finding['status'], 'single_source')
        self.assertEqual(finding['supporting_roles'], ['methodology'])
        self.assertEqual(finding['peer_supporting_roles'], [])
        self.assertEqual(finding['cross_exam']['status'], 'self_defense_only')
        self.assertEqual(result['disagreements'], [])
        self.assertEqual(result['status'], 'partial')

    def test_disputed_opinions_are_kept_apart_and_never_counted_by_majority(self):
        blind = one_role_each()
        cross = {role['id']: cross_with() for role in ROLES}
        cross['reporting'] = cross_with({'R1': 'dispute'})
        result = run_expert_panel(self.doc, client=fake_client(build_table(blind, cross)))
        statuses = sorted(item['status'] for item in result['findings'])
        self.assertEqual(statuses, ['corroborated', 'corroborated', 'corroborated', 'disputed'])
        self.assertEqual(len(result['disagreements']), 1)
        self.assertEqual(len(result['findings']), 4)

    def test_adjudication_policy_is_published_with_the_result(self):
        result = run_expert_panel(self.doc, client=fake_client(build_table(one_role_each())))
        policy = result['adjudication_policy']
        self.assertIn('corroborated', policy)
        self.assertIn('disputed', policy)
        self.assertIn('single_source', policy)
        self.assertIn('span_unbound', policy)
        self.assertIn('independence_caveat', policy)


class ReplayTests(unittest.TestCase):
    def setUp(self):
        self.doc = sample_input()
        self.result = run_expert_panel(self.doc, client=fake_client(build_table(one_role_each())))

    def test_replay_rebuilds_findings_without_calling_a_model(self):
        with patch.object(expert_panel, 'call_model', side_effect=AssertionError('must not call a model')):
            rebuilt = replay(self.result, self.doc)
        self.assertEqual(rebuilt['findings'], self.result['findings'])
        self.assertEqual(rebuilt['rejected'], self.result['rejected'])
        self.assertEqual(rebuilt['disagreements'], self.result['disagreements'])
        self.assertEqual(rebuilt['panel_hash'], self.result['panel_hash'])
        self.assertTrue(verify_envelope(self.result, self.doc))

    def test_replay_is_deterministic_across_runs(self):
        again = replay(self.result, self.doc)
        third = replay(self.result, self.doc)
        self.assertEqual(again, third)
        self.assertEqual(again['findings'], self.result['findings'])

    def test_two_independent_runs_on_the_same_input_are_deep_equal(self):
        first = run_expert_panel(self.doc, client=fake_client(build_table(one_role_each())))
        second = run_expert_panel(self.doc, client=fake_client(build_table(one_role_each())))
        self.assertEqual(first, second)
        self.assertEqual(first['panel_hash'], second['panel_hash'])
        self.assertEqual(first['findings'], second['findings'])

    def test_tampered_raw_output_breaks_replay(self):
        tampered = copy.deepcopy(self.result)
        role = tampered['roles'][0]
        role['blind']['model_output_text'] = blind_text([blind_finding(P2_QUOTE, 'P2', '被替换过的意见')])
        with self.assertRaises(ExpertPanelError) as caught:
            replay(tampered, self.doc)
        self.assertEqual(caught.exception.code, 'replay_mismatch')
        self.assertFalse(verify_envelope(tampered, self.doc))

    def test_replay_refuses_a_different_document(self):
        other = sample_input()
        other['manuscript']['paragraphs'][0]['text'] += '追加的段落内容。'
        with self.assertRaises(ExpertPanelError):
            replay(self.result, other)

    def test_replay_reproduces_a_role_parse_failure(self):
        blind = one_role_each()
        blind['statistics'] = '{not json at all'
        result = run_expert_panel(self.doc, client=fake_client(build_table(blind)))
        failed = [role for role in result['roles'] if role['id'] == 'statistics'][0]
        self.assertEqual(failed['blind']['status'], 'failed')
        self.assertTrue(failed['blind']['model_output_text'])
        rebuilt = replay(result, self.doc)
        self.assertEqual(rebuilt['findings'], result['findings'])
        self.assertEqual(rebuilt['rejected'], result['rejected'])
        self.assertEqual(rebuilt['panel_hash'], result['panel_hash'])
        self.assertTrue(verify_envelope(result, self.doc))

    def test_replay_reproduces_a_cross_exam_parse_failure(self):
        cross = {role['id']: cross_with() for role in ROLES}
        cross['reporting'] = lambda *_args: '{broken'
        result = run_expert_panel(self.doc, client=fake_client(build_table(one_role_each(), cross)))
        failed = [role for role in result['roles'] if role['id'] == 'reporting'][0]
        self.assertEqual(failed['cross_exam']['status'], 'failed')
        self.assertTrue(failed['cross_exam']['model_output_text'])
        rebuilt = replay(result, self.doc)
        self.assertEqual(rebuilt['findings'], result['findings'])
        self.assertEqual(rebuilt['disagreements'], result['disagreements'])
        self.assertEqual(rebuilt['panel_hash'], result['panel_hash'])
        self.assertTrue(verify_envelope(result, self.doc))

    def test_replay_reproduces_a_transport_failure(self):
        def explode(system, user):
            payload = json.loads(user)
            if payload['role_id'] == 'domain_scope' and payload['panel_round'] == 'blind':
                raise RuntimeError('SECRET_TRANSPORT')
            return fake_client(build_table(one_role_each()))(system, user)

        result = run_expert_panel(self.doc, client=explode)
        self.assertEqual(result['status'], 'partial')
        rebuilt = replay(result, self.doc)
        self.assertEqual(rebuilt['findings'], result['findings'])
        self.assertEqual(rebuilt['panel_hash'], result['panel_hash'])


class RepairTests(unittest.TestCase):
    """A non-compliant answer gets exactly one repair request, never a retry loop."""

    def setUp(self):
        self.doc = sample_input()
        self.non_compliant = json.dumps({'findings': [], 'limitations': ['说明。'], 'extra': '多余字段'},
                                        ensure_ascii=False)
        self.compliant = blind_text([blind_finding(P2_QUOTE, 'P2', '拆分说明不足以支撑独立性主张')])

    def run_with(self, entry, cross=None, recorder=None):
        """``entry`` is the role-level fixture for the methodology role."""
        table = build_table(one_role_each(), cross)
        table['methodology'] = entry
        return run_expert_panel(self.doc, client=fake_client(table, recorder=recorder))

    def test_repair_succeeds_and_the_role_enters_the_round(self):
        entry = {'blind': self.non_compliant, 'blind_repair': self.compliant}
        result = self.run_with(entry)
        role = [item for item in result['roles'] if item['id'] == 'methodology'][0]
        self.assertEqual(role['blind']['status'], 'completed')
        self.assertTrue(role['blind']['repair_attempted'])
        self.assertTrue(role['blind']['repair_succeeded'])
        self.assertEqual(role['blind']['model_output_text'], self.compliant)
        self.assertEqual(role['blind']['rejected_output_text'], self.non_compliant)
        self.assertEqual(len(role['blind']['findings']), 1)
        self.assertEqual(role['status'], 'completed')
        self.assertEqual(result['repair_calls'], 1)
        self.assertIn('single-repair-after-schema-failure', result['validation_gates'])

    def test_repair_still_invalid_keeps_the_original_code(self):
        entry = {'blind': self.non_compliant, 'blind_repair': self.non_compliant}
        result = self.run_with(entry)
        role = [item for item in result['roles'] if item['id'] == 'methodology'][0]
        self.assertEqual(role['blind']['status'], 'failed')
        self.assertTrue(role['blind']['repair_attempted'])
        self.assertFalse(role['blind']['repair_succeeded'])
        self.assertEqual(role['blind']['error']['code'], 'invalid_schema')
        self.assertEqual(role['blind']['error']['original_code'], 'invalid_schema')
        self.assertEqual(role['blind']['error']['repair_code'], 'repair_invalid')
        self.assertEqual(role['blind']['findings'], [])
        failure = [item for item in result['role_failures'] if item['role'] == 'methodology'][0]
        self.assertEqual(failure['round'], 'blind')
        self.assertEqual(failure['code'], 'invalid_schema')
        self.assertEqual(failure['repair_code'], 'repair_invalid')
        self.assertTrue(failure['repair_attempted'])
        self.assertFalse(failure['repair_succeeded'])
        self.assertEqual(failure['rejected_output_text'], self.non_compliant)

    def test_repair_request_failure_is_recorded_as_repair_unavailable(self):
        def explode(_system, _user, payload):
            if payload.get('panel_round') == 'blind_repair':
                raise RuntimeError('SECRET_REPAIR_DOWN')
            return self.non_compliant
        result = self.run_with(explode)
        role = [item for item in result['roles'] if item['id'] == 'methodology'][0]
        self.assertEqual(role['blind']['status'], 'failed')
        self.assertTrue(role['blind']['repair_attempted'])
        self.assertFalse(role['blind']['repair_succeeded'])
        self.assertEqual(role['blind']['error']['code'], 'invalid_schema')
        self.assertEqual(role['blind']['error']['repair_code'], 'repair_unavailable')
        self.assertNotIn('SECRET_REPAIR_DOWN', json.dumps(result, ensure_ascii=False))

    def test_repair_request_carries_only_schema_rejected_text_and_task(self):
        recorder = []
        self.run_with({'blind': self.non_compliant, 'blind_repair': self.compliant}, recorder=recorder)
        repair = [call for call in recorder if call['payload'].get('panel_round') == 'blind_repair']
        self.assertEqual(len(repair), 1)
        payload = repair[0]['payload']
        self.assertEqual(set(payload), {'panel_round', 'role_id', 'role_name', 'schema',
                                        'rejected_output', 'task', 'output_contract'})
        self.assertEqual(payload['rejected_output'], self.non_compliant)
        self.assertEqual(payload['schema'], expert_panel.BLIND_SCHEMA)
        self.assertIn('responsibility', payload['task'])
        # No manuscript, no other role's opinion, nothing case specific.
        self.assertNotIn('document', payload)
        self.assertNotIn('computed_facts', payload)
        self.assertNotIn('P2', repair[0]['user'])
        self.assertNotIn('训练集与测试集', repair[0]['user'])
        for role in ROLES:
            if role['id'] != 'methodology':
                self.assertNotIn(role['mandate'], repair[0]['user'])

    def test_repair_prompt_hash_is_recorded_and_matches_the_repair_call(self):
        recorder = []
        result = self.run_with({'blind': self.non_compliant, 'blind_repair': self.compliant},
                                recorder=recorder)
        role = [item for item in result['roles'] if item['id'] == 'methodology'][0]
        repair = [call for call in recorder if call['payload'].get('panel_round') == 'blind_repair'][0]
        self.assertEqual(len(role['blind']['repair_prompt_hash']), 64)
        self.assertEqual(role['blind']['repair_prompt_hash'],
                         digest({'system': repair['system'], 'user': repair['user']}))
        self.assertNotEqual(role['blind']['repair_prompt_hash'], role['prompt_hash'])

    def test_replay_reproduces_the_repair_branch_without_a_model(self):
        result = self.run_with({'blind': self.non_compliant, 'blind_repair': self.compliant})
        with patch.object(expert_panel, 'call_model', side_effect=AssertionError('must not call a model')):
            rebuilt = replay(result, self.doc)
        self.assertEqual(rebuilt['findings'], result['findings'])
        self.assertEqual(rebuilt['panel_hash'], result['panel_hash'])
        role = [item for item in rebuilt['roles'] if item['id'] == 'methodology'][0]
        self.assertTrue(role['blind']['repair_attempted'])
        self.assertTrue(role['blind']['repair_succeeded'])

    def test_success_path_attempts_no_repair_and_keeps_a_stable_hash(self):
        result = self.run_with(one_role_each()['methodology'])
        for role in result['roles']:
            self.assertFalse(role['blind']['repair_attempted'])
            self.assertIsNone(role['blind']['rejected_output_text'])
            self.assertFalse(role['cross_exam']['repair_attempted'])
        self.assertEqual(result['repair_calls'], 0)
        self.assertEqual(result['model_calls'], {'blind': 4, 'cross_examination': 4, 'total': 8})
        self.assertEqual(result['usage_by_round']['repair'], {})
        again = self.run_with(one_role_each()['methodology'])
        self.assertEqual(result['panel_hash'], again['panel_hash'])

    def test_cross_exam_skipped_reason_is_recorded(self):
        blind = {role['id']: blind_text([]) for role in ROLES}
        result = run_expert_panel(self.doc, client=fake_client(build_table(blind)))
        self.assertIn('no_candidates', result['cross_exam_skipped_reason'])
        for role in result['roles']:
            self.assertEqual(role['cross_exam']['status'], 'skipped')
            self.assertEqual(role['cross_exam']['reason'], 'no_candidates')

    def test_repair_budget_is_published(self):
        result = self.run_with(one_role_each()['methodology'])
        self.assertEqual(result['max_model_calls'], 16)
        self.assertIn('repair_code', result['repair_policy'])
        self.assertIn('repair_invalid', result['repair_policy']['repair_code'])
        self.assertIn('repair_unavailable', result['repair_policy']['repair_code'])
        self.assertIn('最多 16 次模型调用', ' '.join(result['limitations']))


class FailureTests(unittest.TestCase):
    def setUp(self):
        self.doc = sample_input()

    def test_garbage_json_degrades_only_that_role(self):
        blind = one_role_each()
        blind['statistics'] = '{not json at all'
        result = run_expert_panel(self.doc, client=fake_client(build_table(blind)))
        self.assertEqual(result['status'], 'partial')
        failed = [role for role in result['roles'] if role['id'] == 'statistics'][0]
        self.assertEqual(failed['status'], 'failed')
        self.assertEqual(failed['blind']['error']['code'], 'invalid_json')
        self.assertEqual(failed['blind']['findings'], [])
        self.assertEqual(len([role for role in result['roles'] if role['status'] == 'completed']), 3)
        self.assertTrue(result['findings'])

    def test_role_exception_leaves_the_other_roles_intact(self):
        fallback = fake_client(build_table(one_role_each()))

        def explode(system, user):
            payload = json.loads(user)
            if payload['role_id'] == 'domain_scope' and payload['panel_round'] == 'blind':
                raise RuntimeError('SECRET_ROLE_FAILURE')
            return fallback(system, user)

        result = run_expert_panel(self.doc, client=explode)
        self.assertEqual(result['status'], 'partial')
        failed = [role for role in result['roles'] if role['id'] == 'domain_scope'][0]
        self.assertEqual(failed['blind']['error']['code'], 'request_failed')
        self.assertNotIn('SECRET_ROLE_FAILURE', json.dumps(result, ensure_ascii=False))
        self.assertEqual(len([role for role in result['roles'] if role['status'] == 'completed']), 3)

    def test_all_roles_failing_yields_a_failed_envelope(self):
        def explode(_system, _user, _payload):
            raise RuntimeError('SECRET_ALL_FAILED')

        result = run_expert_panel(self.doc, client=explode)
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(result['findings'], [])
        self.assertEqual(len(result['role_failures']), len(ROLES))
        self.assertNotIn('SECRET_ALL_FAILED', json.dumps(result, ensure_ascii=False))

    def test_failed_cross_examination_does_not_discard_valid_opinions(self):
        cross = {role['id']: cross_with() for role in ROLES}
        cross['statistics'] = lambda *_args: '{broken'
        result = run_expert_panel(self.doc, client=fake_client(build_table(one_role_each(), cross)))
        self.assertEqual(result['status'], 'partial')
        self.assertTrue(result['findings'])
        degraded = [role for role in result['roles'] if role['id'] == 'statistics'][0]
        self.assertEqual(degraded['cross_exam']['status'], 'failed')
        self.assertTrue(degraded['blind']['findings'])


class SecurityTests(unittest.TestCase):
    def setUp(self):
        self.doc = sample_input()

    def test_envelope_contains_no_credential_material(self):
        # Assembled from parts so this file never contains a literal that the
        # release credential scanner would (correctly) refuse to package.
        sentinel = 'sk-' + 'SENTINEL' + '-CREDENTIAL' + '-MUST' + '-NOT' + '-LEAK'
        with patch.dict(os.environ, {'LUNHENG_API_KEY': sentinel}):
            result = run_expert_panel(self.doc, client=fake_client(build_table(one_role_each())))
        self.assertNotIn(sentinel, json.dumps(result, ensure_ascii=False))

    def test_panel_never_reads_the_credential_store(self):
        with patch('prototype.key_store.get_api_key', side_effect=AssertionError('must not read the key store')):
            result = run_expert_panel(self.doc, client=fake_client(build_table(one_role_each())))
        self.assertEqual(result['status'], 'completed')
        source = Path(expert_panel.__file__).read_text(encoding='utf-8')
        self.assertNotIn('get_api_key', source)
        self.assertNotIn('key_store', source)

    def test_model_exception_text_is_not_exposed(self):
        def explode(*_args):
            raise RuntimeError('SECRET_REQUEST_BODY')
        result = run_expert_panel(self.doc, client=explode)
        self.assertNotIn('SECRET_REQUEST_BODY', json.dumps(result, ensure_ascii=False))
        self.assertEqual(result['role_failures'][0]['code'], 'request_failed')


class EnvelopeTests(unittest.TestCase):
    def setUp(self):
        self.doc = sample_input()
        self.result = run_expert_panel(self.doc, client=fake_client(build_table(one_role_each())))

    def test_envelope_exposes_the_required_fields(self):
        result = self.result
        self.assertEqual(result['schema_version'], SCHEMA_VERSION)
        self.assertIn(result['status'], ('completed', 'partial', 'failed'))
        self.assertEqual(result['model'], 'OFFLINE-PANEL')
        self.assertEqual(result['usage'], {'input_tokens': 960, 'output_tokens': 480})
        self.assertEqual(result['total_elapsed_ms'], 88)
        self.assertEqual(result['model_calls'], {'blind': 4, 'cross_examination': 4, 'total': 8})
        self.assertEqual(len(result['roles']), 4)
        for role in result['roles']:
            self.assertIn(role['id'], expert_panel.ROLE_IDS)
            self.assertTrue(role['name'])
            self.assertTrue(role['responsibility'])
            self.assertTrue(role['blind']['model_output_text'])
            self.assertEqual(len(role['prompt_hash']), 64)
        self.assertTrue(result['validation_gates'])
        self.assertTrue(result['limitations'])
        self.assertEqual(len(result['panel_hash']), 64)
        self.assertEqual(len(result['envelope_hash']), 64)
        self.assertEqual(result['panel_hash'], digest(expert_panel._projection(result)))

    def test_raw_output_is_retained_for_offline_replay(self):
        for role in self.result['roles']:
            self.assertTrue(role['blind']['model_output_text'])
            self.assertEqual(len(role['blind']['model_output_sha256']), 64)
            self.assertTrue(role['cross_exam']['model_output_text'])
            self.assertEqual(len(role['cross_exam']['model_output_sha256']), 64)

    def test_envelope_makes_no_unsupported_model_count_claim(self):
        text = json.dumps(self.result, ensure_ascii=False)
        self.assertNotIn('六模型', text)
        self.assertEqual(len(self.result['roles']), 4)
        self.assertIn('不是 4 位人类专家', ' '.join(self.result['limitations']))

    def test_input_hash_binds_the_reviewed_document(self):
        self.assertEqual(self.result['input_hash'], digest(self.doc))
        self.assertEqual(self.result['facts_hash'], self.result['computed_facts']['facts_hash'])


if __name__ == '__main__':
    unittest.main()
