import copy
import unittest

from prototype.engine import rebuttal, review, sample_input, sample_revision
from prototype.workspace_assistant import answer_workspace


class WorkspaceAssistantTests(unittest.TestCase):
    def setUp(self):
        self.review = review(sample_input())
        self.session = {'review': self.review, 'history': [self.review]}

    def test_open_findings_return_real_navigation_actions(self):
        result = answer_workspace('帮我定位尚未解决的问题', self.session)
        self.assertEqual(result['engine'], 'local-deterministic-tools')
        self.assertIn('4 张', result['answer'])
        self.assertEqual(result['actions'][0]['action'], 'locate_finding')
        self.assertEqual(result['actions'][0]['finding_id'], 'data.leakage')

    def test_evidence_response_contains_quote_not_model_invention(self):
        result = answer_workspace('展开 data.leakage 的证据', self.session)
        self.assertIn('两个集合互不重叠', result['answer'])
        self.assertEqual(result['actions'][0]['finding_id'], 'data.leakage')
        self.assertEqual(result['evidence'][0]['paragraph_id'], 'P2')

    def test_last_recheck_uses_changed_roles_and_closed_ids(self):
        second = rebuttal(self.review, sample_revision(), '已修订')
        result = answer_workspace('查看上一次复核结果', {'review': second, 'history': [self.review, second]})
        self.assertIn('实际重算 5 类角色', result['answer'])
        self.assertIn('关闭 3 张', result['answer'])
        self.assertEqual(result['actions'][0]['action'], 'show_recheck')

    def test_related_findings_share_a_real_anchor(self):
        value = copy.deepcopy(self.review)
        first, second = value['findings'][:2]
        first['anchors'][0]['paragraph_id'] = first['anchors'][0]['ref'] = 'P2'
        second['anchors'][0]['paragraph_id'] = second['anchors'][0]['ref'] = 'P2'
        result = answer_workspace('找出与 data.leakage 有关的其他工单', {'review': value, 'history': [value]})
        self.assertIn('statistics.accuracy', result['answer'])
        self.assertTrue(any(action.get('finding_id') == 'statistics.accuracy' for action in result['actions']))

    def test_remaining_summary_and_empty_workspace_are_honest(self):
        result = answer_workspace('总结当前稿件尚未完成的工作', self.session)
        self.assertIn('高风险未决 2', result['answer'])
        self.assertIn('作者确认 1', result['answer'])
        empty = answer_workspace('总结剩余工作', {})
        self.assertEqual(empty['actions'][0]['action'], 'start_review')
        self.assertIn('尚未完成审查', empty['answer'])

    def test_input_session_is_never_mutated(self):
        before = copy.deepcopy(self.session)
        answer_workspace('总结剩余工作', self.session)
        self.assertEqual(self.session, before)


if __name__ == '__main__':
    unittest.main()
