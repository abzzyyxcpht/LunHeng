from __future__ import annotations

import unittest

from tools.snapshot_v8_ecosystem import (
    HUB_ASSET_SPECS,
    hub_detail_url,
    select_exact_hub_asset,
    summarize_pr,
    render_hub_markdown,
    render_pr_markdown,
)


class SnapshotV8EcosystemTests(unittest.TestCase):
    def test_exact_asset_selection_ignores_fuzzy_decoy(self):
        spec = HUB_ASSET_SPECS[0]
        candidates = [
            {'name': 'other-skill', 'plugin_type': 'skill', 'moderation_status': 'APPROVED'},
            {
                'name': spec['name'],
                'plugin_type': spec['plugin_type'],
                'moderation_status': 'APPROVED',
                'asset_id': 'abc123',
                'latest_version': spec['expected_version'],
            },
        ]
        found = select_exact_hub_asset(spec, candidates)
        self.assertIsNotNone(found)
        self.assertEqual(found['asset_id'], 'abc123')
        url = hub_detail_url(found['plugin_type'], found['asset_id'])
        self.assertEqual(url, 'https://agentichub.openjiuwen.com/skills/abc123')

        self.assertIsNone(select_exact_hub_asset(spec, candidates[:1]))
        bad = dict(candidates[1], moderation_status='PENDING')
        self.assertEqual(select_exact_hub_asset(spec, [bad])['moderation_status'], 'PENDING')

    def test_hub_url_routes_and_markdown_reflect_approval_truth(self):
        self.assertIn('/skills/id1', hub_detail_url('swarmskill', 'id1'))
        self.assertIn('/assets/id2', hub_detail_url('agent-plugin', 'id2'))
        rows = [
            {
                'kind_label': 'Skill', 'name': 'a', 'display_name': '资产A', 'version': '1.0.0',
                'plugin_type': 'skill', 'status': 'APPROVED', 'url': hub_detail_url('skill', 'x1'),
                'verify_ok': True, 'install_count': 2,
            },
            {
                'kind_label': 'Plugin', 'name': 'b', 'display_name': '资产B', 'version': '2.0.0',
                'plugin_type': 'agent-plugin', 'status': 'PENDING', 'url': hub_detail_url('agent-plugin', 'x2'),
                'verify_ok': False, 'install_count': 0,
            },
        ]
        md = render_hub_markdown(rows)
        self.assertIn('正式上架', md)
        self.assertIn('未上架', md)
        self.assertIn('https://agentichub.openjiuwen.com/skills/x1', md)
        self.assertNotIn('Pending Manual Upload', md)

    def test_pr_summary_never_calls_open_pr_merged(self):
        merged = summarize_pr(
            'openJiuwen-ai/agent-core',
            {'number': 4129, 'state': 'closed', 'merged': True, 'merged_at': '2026-12-19T05:32:38Z',
             'merge_commit_sha': '9e11bfe', 'labels': [{'name': 'ci-successful'}], 'title': 'feat: rail'},
            'ToolBudgetAuditRail',
        )
        self.assertTrue(merged['is_merged'])
        self.assertIn('已合并', merged['status_label'])

        green_open = summarize_pr(
            'openJiuwen-ai/agent-core',
            {'number': 3731, 'state': 'open', 'merged': False, 'merged_at': None,
             'labels': [{'name': 'ci-successful'}], 'title': 'fix: logger'},
            '日志流修复',
        )
        self.assertFalse(green_open['is_merged'])
        self.assertIn('CI 全绿', green_open['status_label'])
        self.assertNotIn('已合并', green_open['status_label'])

        md = render_pr_markdown([merged, green_open])
        self.assertIn('#4129', md)
        self.assertIn('已合并', md)
        self.assertIn('CI 全绿（待审）', md)


if __name__ == '__main__':
    unittest.main()
