"""Author report acceptance: offline, truthful boundaries and untrusted text."""
import copy
import json
from html.parser import HTMLParser
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from prototype.engine import review, rebuttal, sample_input, sample_revision
from prototype.session_store import SessionStore
from prototype.tests.test_triage import fixture
from prototype.tests.test_counterevidence import fixture as counter_fixture, response_for
from prototype.tests.test_revision import baseline_fixture, snapshot
from prototype.counterevidence import build_counterevidence_pack, review_counterevidence
from prototype.revision import compute_revision
from prototype.triage import append_decision
from prototype.audit_io import import_audit
from prototype.expert_panel import ROLES, run_expert_panel
from prototype.tests.test_expert_panel import (P1_QUOTE, NOT_IN_MANUSCRIPT, blind_finding,
                                              blind_text, build_table, cross_with, fake_client)


class Tags(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = []
        self.attrs = []

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        self.attrs.extend(attrs)


class ReportExportTests(unittest.TestCase):
    def setUp(self):
        try:
            from prototype.report_export import build_author_report
        except ImportError:
            self.fail('Author report export has not been implemented')
        self.build = build_author_report

    def payload(self, doc=None):
        return {'review': review(doc or sample_input())}

    def test_rule_report_has_actions_and_recomputed_facts_without_model(self):
        with patch('socket.socket', side_effect=AssertionError('network forbidden')):
            result = self.build(self.payload())
        self.assertEqual(set(result), {'html', 'markdown', 'summary'})
        self.assertIn('当前行动清单', result['markdown'])
        self.assertIn('程序复算', result['markdown'])
        self.assertIn('statistics.accuracy', result['markdown'])
        self.assertGreater(result['summary']['rule_confirmed'], 0)
        self.assertEqual(result['summary']['semantic_retained'], 0)
        self.assertIn('尚未发起模型审查', result['markdown'])
        self.assertIn('不证明实验真实性', result['markdown'])
        intro, actions = result['markdown'].split('## 当前行动清单', 1)
        self.assertNotIn('保留模型候选 0 项', intro)
        self.assertNotIn('本版数值底稿', intro)
        self.assertIn('建议下一步', actions)
        self.assertIn('<table class="action-items">', result['html'])
        self.assertIn('核查覆盖与投稿准备清单', result['markdown'])
        self.assertIn('不代表期刊录用标准', result['markdown'])
        self.assertIn('证据关系索引', result['markdown'])
        self.assertIn('确定性规则', result['markdown'])

    def test_targeted_recheck_report_names_actual_and_retained_roles(self):
        first = review(sample_input())
        second = rebuttal(first, sample_revision(), '按修订材料复核')
        result = self.build({'review': second, 'history': [first, second]})
        self.assertIn('定向复核执行范围', result['markdown'])
        self.assertIn('实际重算角色', result['markdown'])
        self.assertIn('沿用原角色结果（未重算）', result['markdown'])
        self.assertIn('changed_roles', result['html'])

    def test_output_is_stable_and_never_mutates_input(self):
        payload = self.payload()
        before = copy.deepcopy(payload)
        self.assertEqual(self.build(payload), self.build(payload))
        self.assertEqual(payload, before)

    def test_word_locations_name_paragraphs_and_unambiguous_cells_without_page_numbers(self):
        from prototype.report_export import _location
        from prototype.closure_evidence import _excerpt
        from prototype.tables import table_paragraph
        prose = {'id': 'D4', 'text': 'Results', 'locator': {'kind': 'docx-paragraph', 'paragraph': 4}}
        table = table_paragraph('T1', '3', 'Results', None, [[('Model', 1), ('Test', 2)],
                                [('XNet', 1), ('91.4', 1), ('92.4', 1)]], 1, {'kind': 'docx-table', 'table': 1})
        self.assertIn('Word 第 4 段', _location({'paragraph_id': 'D4'}, {'D4': prose}))
        label = 'Word 第 1 张表 · 第 2 行第 3 列'
        a, b = table['table']['cells'][1][2]
        anchor = {'paragraph_id': 'T1', 'start': a, 'end': b}
        self.assertIn(label, _location(anchor, {'T1': table}))
        self.assertIn(label, _excerpt(table, a, b)['location'])
        a, b = table['table']['cells'][0][1]  # This heading spans two columns.
        location = _location({**anchor, 'start': a, 'end': b}, {'T1': table})
        self.assertIn('Word 第 1 张表', location)
        self.assertNotIn('列', location)
        self.assertNotIn('物理页', location)

    def test_text_import_report_uses_source_lines_instead_of_physical_page(self):
        from prototype.ingest import ingest_document
        for name in ('paper.txt', 'paper.md'):
            with self.subTest(filename=name):
                imported = ingest_document(name, b'Title\n\nReference 10.1038/nature12373.\n')
                result = self.build({'review': review(imported['document']),
                                     'provenance': imported['provenance']})
                self.assertIn('文本第 3 行', result['html'])
                self.assertIn('文本第 3 行', result['markdown'])
                self.assertIn('PG1-P2', result['html'])
                self.assertNotIn('物理页 1', result['html'])

    def test_structured_evidence_fields_are_not_reported_as_manuscript_paragraphs(self):
        result = self.build(self.payload())
        self.assertIn('训练集清单', result['html'])
        self.assertIn('表 1 报告准确率', result['html'])
        self.assertNotIn('段落 experiment.', result['html'])

    def test_pdf_import_report_preserves_physical_page_location(self):
        from prototype.ingest import ingest_document
        from prototype.tests.test_ingest import pdf_bytes
        imported = ingest_document('paper.pdf', pdf_bytes('Reference 10.1038/nature12373.'))
        result = self.build({'review': review(imported['document']),
                             'provenance': imported['provenance']})
        self.assertIn('物理页 1', result['html'])
        self.assertNotIn('文本第', result['html'])

    def test_revision_report_uses_each_text_versions_source_lines(self):
        from prototype.ingest import ingest_document
        content = b'A sufficiently long title\n\nA source statement for the offline fixture.\n'
        old = ingest_document('paper.txt', content)
        new = ingest_document('paper.txt', b'\n\n' + content)
        baseline = baseline_fixture(old['document'], old['provenance'])
        current = snapshot(new['document'], provenance=new['provenance'])
        current['revision'] = {'baseline': baseline, 'report': compute_revision(baseline, current)}
        result = self.build(current)
        self.assertIn('原位置：文本第 1 行', result['html'])
        self.assertIn('当前匹配：文本第 3 行', result['html'])
        self.assertNotIn('物理页 1', result['html'])

    def assert_report_local_links(self, tags):
        ids = [value for name, value in tags.attrs if name == 'id']
        self.assertEqual(len(ids), len(set(ids)))
        self.assertFalse(any(name.startswith('on') or name == 'src' for name, value in tags.attrs))
        links = [value for name, value in tags.attrs if name == 'href']
        self.assertTrue(links)
        for link in links:
            self.assertRegex(link, r'\A#(?:action|evidence)-A[0-9]{2,}\Z')
            self.assertIn(link[1:], ids)

    def test_untrusted_title_quote_and_note_do_not_create_markup_or_scripts(self):
        doc, semantic = fixture()
        evil = '<script>alert("x")</script>[click](javascript:alert(1)) 中文🧪'
        doc['manuscript']['title'] = evil
        # Rebuild valid source-bound candidate after altering its source text.
        from prototype.engine import digest
        import hashlib
        paragraph = doc['manuscript']['paragraphs'][0]
        paragraph['text'] = evil
        finding = semantic['findings'][0]
        finding['quote'] = evil
        finding['source_anchor']['content_hash'] = hashlib.sha256(evil.encode()).hexdigest()
        finding['source_anchor']['quote_hash'] = hashlib.sha256(evil.encode()).hexdigest()
        finding['anchors'] = [copy.deepcopy(finding['source_anchor'])]
        finding['evidence'] = [{'paragraph_id': paragraph['id'], 'quote': evil,
                                'role': 'claim', 'source_anchor': copy.deepcopy(finding['source_anchor'])}]
        semantic['input_hash'] = digest(doc)
        triage = append_decision(doc, semantic, [], [], finding['id'], 'accept', evil)
        result = self.build({'review': review(doc), 'semantic': semantic, 'triage': triage})
        tags = Tags()
        tags.feed(result['html'])
        self.assertNotIn('script', tags.tags)
        self.assertNotIn('img', tags.tags)
        self.assertNotIn('iframe', tags.tags)
        self.assert_report_local_links(tags)
        self.assertIn('&lt;script&gt;', result['html'])
        self.assertNotIn('<script>', result['markdown'])
        self.assertNotIn('[click](javascript:', result['markdown'])
        self.assertIn('中文🧪', result['html'])

    def test_rejects_tampered_payload_and_oversized_input(self):
        bad = self.payload()
        bad['review']['findings'][0]['title'] = 'forged'
        for payload in [None, [], {}, bad, {'review': 'not-a-review'}]:
            with self.subTest(payload=type(payload)), self.assertRaises(ValueError):
                self.build(payload)
        large = self.payload()
        large['unused'] = '界' * (2 * 1024 * 1024)
        with self.assertRaisesRegex(ValueError, '4 MiB'):
            self.build(large)

    def test_saved_author_acceptance_does_not_close_model_or_rule_findings(self):
        doc, semantic = fixture()
        events = append_decision(doc, semantic, [], [], semantic['findings'][0]['id'],
                                 'accept', '请保留这条核对建议。')
        result = self.build({'review': review(doc), 'semantic': semantic, 'triage': events})
        self.assertEqual(result['summary']['author_events'], 1)
        self.assertEqual(result['summary']['semantic_retained'], 1)
        self.assertGreater(result['summary']['rule_confirmed'], 0)
        self.assertIn('作者采纳', result['markdown'])
        self.assertIn('请保留这条核对建议', result['markdown'])
        self.assertIn('不自动关闭', result['markdown'])
        self.assertIn(semantic['findings'][0]['quote'], result['markdown'])

    def test_rule_resolution_is_explicitly_limited_to_same_rule(self):
        first = review(sample_input())
        second = rebuttal(first, sample_revision(), '修正合成记录。')
        result = self.build({'review': second, 'history': [first, second]})
        self.assertGreater(result['summary']['rule_resolved'], 0)
        self.assertIn('已解决（仅本条规则）', result['markdown'])
        self.assertNotIn('全部问题已解决', result['markdown'])

    def test_latex_closures_show_two_bound_versions_in_html_and_markdown(self):
        from prototype.ingest import ingest_document
        data = Path(__file__).resolve().parents[1] / 'data'
        def read(name):
            return ingest_document(name, (data / name).read_bytes())['document']
        first = review(read('latex_showcase.tex'))
        initial = self.build({'review': first})
        self.assertIn('<mark>91.4</mark>', initial['html'])
        self.assertIn('<mark>92.4</mark>%', initial['html'])
        self.assertNotIn('<mark>', initial['markdown'])
        second = rebuttal(first, read('latex_showcase_revised.tex'), '按表格和原文复核。')
        third = rebuttal(second, response='本轮仅说明，稿件与上一版相同。')
        result = self.build({'review': third, 'history': [first, second, third]})
        self.assertEqual(len(second['rebuttal']['closed_ids']), 4)
        self.assertEqual(result['html'].count('<table class="revision-excerpts">'), 4)
        self.assertIn('data-side="原稿 · v1"', result['html'])
        self.assertIn('data-side="修订稿 · v2"', result['html'])
        self.assertEqual(result['markdown'].count('| 核对项目 | 原稿 · v1 | 修订稿 · v2 |'), 4)
        self.assertIn('is<ins> not</ins> statistically significant', result['html'])
        self.assertIn('<del>92.4%</del>', result['html'])
        self.assertIn('<ins>91.4%</ins>', result['html'])
        self.assertNotIn('<del></del>', result['html'])
        self.assertNotIn('<ins>', result['markdown'])
        self.assertIn('is not statistically significant', result['markdown'])
        for output in (result['html'], result['markdown']):
            history = output.split('作者回应与规则复核历史', 1)[1].split('模型意见与作者决定', 1)[0]
            for value in ('92.4', '91.4', '9,000', '10,000', '本轮新增规则关闭：无'):
                self.assertIn(value, history)
            self.assertEqual(history.count('这处变动也列在'), 1)
            self.assertNotIn('修订稿 · v3', history)

    def test_revision_markup_escapes_inside_and_outside_unicode_change_ranges(self):
        from prototype.report_export import _marked_excerpt
        old, new = '🧪 <注> & "<del>X</del>"', '🧪 <注> & "<ins>Y</ins>"'
        edit = {'before_start': old.index('<del>'), 'before_end': old.rindex('"'),
                'after_start': new.index('<ins>'), 'after_end': new.rindex('"')}
        output = _marked_excerpt(new, [edit], 'after')
        self.assertEqual(output, '🧪 &lt;注&gt; &amp; &quot;<ins>&lt;ins&gt;Y&lt;/ins&gt;</ins>&quot;')
        self.assertIn('<del>&lt;del&gt;X&lt;/del&gt;</del>', _marked_excerpt(old, [edit], 'before'))

    def test_final_record_without_predecessor_does_not_invent_revision_text(self):
        first = review(sample_input())
        second = rebuttal(first, sample_revision(), '已补充材料。')
        result = self.build({'review': second})
        self.assertNotIn('<table class="revision-excerpts">', result['html'])
        for output in (result['html'], result['markdown']):
            self.assertIn('缺少与本轮直接相连的前版快照', output)
            self.assertIn('原始记录值', output)

    def test_archived_page_scope_and_counterevidence_are_not_fulltext_approval(self):
        session, full = counter_fixture()
        pack = build_counterevidence_pack(session, full)
        value = review_counterevidence(session, full, Mock(return_value=response_for(pack)))
        session['counterevidence'] = {'full_source': full, 'result': value}
        result = self.build(session)
        self.assertIn('审查页：1', result['markdown'])
        self.assertIn('未审页：2, 3', result['markdown'])
        self.assertIn('可能补足', result['markdown'])
        self.assertIn('完整回答', result['markdown'])
        self.assertIn('同一研究', result['markdown'])
        self.assertIn(value['decisions'][0]['evidence'][0]['quote'], result['markdown'])
        self.assertIn('不证明全文没有答案', result['markdown'])

    def test_revision_pending_obligations_separate_old_and_current_candidates(self):
        baseline = baseline_fixture()
        doc = copy.deepcopy(baseline['review']['input_snapshot'])
        doc['manuscript']['paragraphs'][0]['text'] += ' 新增限定说明。'
        current = snapshot(doc)
        current['revision'] = {'baseline': baseline, 'report': compute_revision(baseline, current)}
        result = self.build(current)
        self.assertEqual(result['summary']['semantic_retained'], 0)
        self.assertEqual(result['summary']['revision_requires_recheck'], 1)
        self.assertIn('历史意见待复核', result['markdown'])
        self.assertIn('历史作者决定，不能迁移为新结论', result['markdown'])
        self.assertIn('上下文变化', result['markdown'])
        self.assertIn('不继承为当前结论', result['markdown'])

    def test_existing_real_audit_archives_export_without_network(self):
        root = Path(__file__).resolve().parents[1] / 'data'
        for name in ('v3_legacy_audit.json', 'v4_replay_audit.json', 'v4_public_replay_audit.json'):
            with self.subTest(name=name):
                payload = import_audit(json.loads((root / name).read_text(encoding='utf-8')))
                result = self.build(payload)
                self.assertIn(payload['review']['input_hash'], result['markdown'])
                self.assertTrue(result['summary']['session_hash'])
                self.assertIn('@page', result['html'])
                self.assertIn('Content-Security-Policy', result['html'])

    def test_withheld_candidate_retained_in_details_but_not_action_matrix(self):
        doc, semantic = fixture()
        semantic['withheld_findings'] = semantic.pop('findings')
        semantic['findings'] = []
        result = self.build({'review': review(doc), 'semantic': semantic})
        self.assertEqual(result['summary']['semantic_retained'], 0)
        self.assertEqual(result['summary']['semantic_withheld'], 1)
        action_text = result['markdown'].split('当前行动清单', 1)[1].split('程序复算', 1)[0]
        self.assertNotIn('需要作者核对', action_text)
        self.assertIn('复核弃权', result['markdown'])

    def test_invalid_quote_is_rejected_before_export(self):
        doc, semantic = fixture()
        semantic['findings'][0]['quote'] = '这段文字在原文中完全不存在。'
        with self.assertRaises(ValueError):
            self.build({'review': review(doc), 'semantic': semantic})

    def test_rule_rebuttal_notes_and_recheck_history_survive_report(self):
        first = review(sample_input())
        second = rebuttal(first, sample_revision(), '补交修订记录，核对<实验>与统计表。')
        third = rebuttal(second, sample_revision(), '未改材料，仅补充解释<script>alert(1)</script>。')
        result = self.build({'review': third, 'history': [first, second, third]})
        self.assertEqual(result['summary']['reply_count'], 2)
        self.assertIn('作者回应与规则复核历史', result['markdown'])
        self.assertIn('核对&lt;实验&gt;与统计表', result['html'])
        self.assertIn('&lt;script&gt;alert(1)&lt;/script&gt;', result['html'])
        self.assertNotIn('<script>', result['html'])
        self.assertIn('材料变化：无', result['markdown'])
        self.assertIn('本轮新增规则关闭：无', result['markdown'])
        self.assertIn('数据完整性审查员', result['markdown'])
        self.assertEqual(result['html'].count('补交修订记录，核对&lt;实验&gt;与统计表。'), 1)
        self.assertEqual(result['html'].count('未改材料，仅补充解释&lt;script&gt;alert(1)&lt;/script&gt;。'), 1)
        self.assertIn(first['input_hash'], result['markdown'])
        self.assertIn(second['input_hash'], result['markdown'])

    def test_explanation_without_new_material_does_not_claim_resolution(self):
        first = review(sample_input())
        second = rebuttal(first, response='仅解释，没有新材料。')
        result = self.build({'review': second, 'history': [first, second]})
        self.assertEqual(result['summary']['reply_count'], 1)
        self.assertEqual(result['summary']['rule_resolved'], 0)
        self.assertIn('本轮新增规则关闭：无', result['markdown'])
        self.assertIn('不会凭作者解释自动关闭问题', result['markdown'])

    def test_panel_only_actions_survive_both_export_formats(self):
        doc = sample_revision()
        doc['references'] = []
        current = review(doc)
        self.assertEqual(current['findings'], [])
        title, action = '补充实验设置的核对意见', '请补交参数与随机种子说明。'
        blind = {'methodology': blind_text([
            blind_finding(P1_QUOTE, 'P1', title, suggested_action=action)])}
        cases = [
            ('corroborated', '多角色一致', None),
            ('disputed', '存在分歧', {'reporting': cross_with({'R1': 'dispute'})}),
            ('single_source', '单一角色来源', {role['id']: '{invalid' for role in ROLES}),
        ]
        for status, label, cross in cases:
            with self.subTest(status=status), patch('socket.socket', side_effect=AssertionError('network forbidden')):
                panel = run_expert_panel(doc, client=fake_client(build_table(blind, cross)))
                self.assertEqual(panel['findings'][0]['status'], status)
                result = self.build({'review': current, 'expert_panel': panel})
                for format_name in ('html', 'markdown'):
                    actions = result[format_name].split('当前行动清单', 1)[1].split('程序复算', 1)[0]
                    self.assertIn(title, actions)
                    self.assertIn(action, actions)
                    self.assertIn(label, actions)
                    self.assertIn('段落 P1', actions)
                    self.assertNotIn('当前没有待处理', actions)
                    self.assertFalse('尚未发起模型审查' in result[format_name],
                                     'A saved panel must not be described as no model review')
                self.assertEqual(result['summary']['panel_retained'], 1)

    def test_unbound_panel_opinion_is_not_counted_as_retained_or_actionable(self):
        doc = sample_input()
        title = '原文不支持的拒收意见'
        blind = {'methodology': blind_text([blind_finding(NOT_IN_MANUSCRIPT, 'P1', title)])}
        panel = run_expert_panel(doc, client=fake_client(build_table(blind)))
        self.assertEqual(panel['findings'][0]['status'], 'span_unbound')
        result = self.build({'review': review(doc), 'expert_panel': panel})
        self.assertEqual(result['summary']['panel_findings'], 1)
        self.assertEqual(result['summary']['panel_rejected'], 1)
        for format_name in ('html', 'markdown'):
            actions = result[format_name].split('当前行动清单', 1)[1].split('程序复算', 1)[0]
            self.assertNotIn(title, actions)
            self.assertIn(title, result[format_name])
            self.assertIn('保留意见 0 条', result[format_name])
        self.assertEqual(result['summary']['panel_retained'], 0)

    def test_export_rejects_panel_completion_state_that_disagrees_with_replay(self):
        doc = sample_input()
        panel = run_expert_panel(doc, client=fake_client(
            build_table({'statistics': '{invalid'})))
        self.assertEqual(panel['status'], 'partial')
        panel['status'] = 'completed'
        with self.assertRaisesRegex(ValueError, '评审团'):
            self.build({'review': review(doc), 'expert_panel': panel})

    def test_shared_panel_evidence_keeps_every_proposal_and_action(self):
        proposals = [
            blind_finding(P1_QUOTE, 'P1', 'Audit split independence', reason='Split evidence missing.',
                          suggested_action='Publish split identifiers.'),
            blind_finding(P1_QUOTE, 'P1', 'Report uncertainty', reason='Sampling uncertainty missing.',
                          suggested_action='Report confidence interval.'),
        ]
        blind = dict(zip(('methodology', 'statistics'), [blind_text([item]) for item in proposals]))
        for status, cross in (('corroborated', None),
                              ('disputed', {'reporting': cross_with({'R2': 'dispute'})})):
            with self.subTest(status=status), patch('socket.socket', side_effect=AssertionError('network forbidden')):
                panel = run_expert_panel(sample_input(), client=fake_client(build_table(blind, cross)))
                self.assertEqual(len(panel['findings']), 1)
                self.assertEqual(panel['findings'][0]['status'], status)
                before = copy.deepcopy(panel)
                result = self.build({'review': review(sample_input()), 'expert_panel': panel})
                self.assertEqual(panel, before)
                self.assertEqual(result['summary']['panel_retained'], 1)
                for fmt in ('html', 'markdown'):
                    actions = result[fmt].split('当前行动清单', 1)[1].split('程序复算', 1)[0]
                    details = result[fmt].split('专家评审团：', 1)[1].split('保留的分歧', 1)[0]
                    for proposal in proposals:
                        self.assertIn(proposal['title'], actions)
                        self.assertIn(proposal['suggested_action'], actions)
                        for field in ('title', 'reason', 'suggested_action'):
                            self.assertIn(proposal[field], details)
                    for role in panel['roles'][:2]:
                        self.assertIn(role['name'], details)
                    self.assertIn('共享证据组状态不等于各建议独立获支持', result[fmt])

    def test_same_title_panel_proposals_have_independent_evidence_and_return_targets(self):
        doc = sample_revision()
        doc['references'] = []
        blind = {role: blind_text([blind_finding(P1_QUOTE, 'P1', '核对实验设置', reason=reason)])
                 for role, reason in [('methodology', '核对分组方案'), ('statistics', '核对波动范围')]}
        panel = run_expert_panel(doc, client=fake_client(build_table(blind)))
        group = panel['findings'][0]
        self.assertEqual(len(group['proposals']), 2)
        result = self.build({'review': review(doc), 'expert_panel': panel})
        tags = Tags()
        tags.feed(result['html'])
        self.assert_report_local_links(tags)
        for i, proposal in enumerate(group['proposals'], 1):
            code = f'A{i:02d}'
            detail = result['html'].split(f'id="evidence-{code}"', 1)[1].split('<h', 1)[0]
            self.assertIn(f'href="#action-{code}"', detail)
            self.assertIn(proposal['reason'], detail)
            self.assertIn(f'{code} · 组内建议 {i}', result['markdown'])

    def test_secondary_panel_proposals_are_escaped_in_both_formats(self):
        evil = '<script>second()</script>[bad](javascript:alert(1))'
        blind = {'methodology': blind_text([blind_finding(P1_QUOTE, 'P1', 'First proposal')]),
                 'statistics': blind_text([blind_finding(P1_QUOTE, 'P1', evil,
                                                         reason=evil, suggested_action=evil)])}
        panel = run_expert_panel(sample_input(), client=fake_client(build_table(blind)))
        result = self.build({'review': review(sample_input()), 'expert_panel': panel})
        for fmt in ('html', 'markdown'):
            self.assertIn('&lt;script&gt;', result[fmt])
            self.assertNotIn('<script>', result[fmt])
        self.assertNotIn('[bad](javascript:', result['markdown'])
        tags = Tags()
        tags.feed(result['html'])
        self.assertNotIn('script', tags.tags)
        self.assert_report_local_links(tags)

    def test_legacy_malformed_render_fields_are_rejected_before_export(self):
        doc, original = fixture()
        bad_evidence = {**original['findings'][0], 'evidence': [{'quote': None}]}
        for field, value in (('rejected_findings', [None]), ('rejected_findings', None), ('status', {}),
                             ('withheld_findings', [{}]), ('findings', [bad_evidence]),
                             ('withheld_findings', [bad_evidence])):
            with self.subTest(field=field, value=value):
                semantic = {**original, field: value}
                with self.assertRaises(ValueError):
                    self.build({'review': review(doc), 'semantic': semantic})

    def test_audit_import_and_report_reject_foreign_reference_results(self):
        from prototype.references import check_references
        from prototype.tests.test_references import DOI, TITLE, payload as metadata_response
        doc = sample_input()
        doc['references'] = [{'id': 'R1', 'doi': DOI, 'title': TITLE}]
        checks = check_references(doc, transport=lambda *args: metadata_response())
        doc['references'][0]['doi'] = '10.1000/other'
        current = review(doc)
        with self.assertRaisesRegex(ValueError, '引文'):
            self.build({'review': current, 'reference_checks': checks})
        with self.assertRaisesRegex(ValueError, '引文'):
            import_audit({'reviews': [current], 'reference_checks': checks})


if __name__ == '__main__':
    unittest.main()
