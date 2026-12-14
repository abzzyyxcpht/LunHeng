# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Unit tests for prototype.debate_matrix (Counterfactual Debate Matrix & Heterogeneous Routing)."""
from __future__ import annotations

import socket
import unittest
from unittest.mock import patch

from prototype.debate_matrix import (
    CANONICAL_ROLE_IDS,
    HETEROGENEOUS_PROVIDER_PRESETS,
    RECOMMENDED_HETEROGENEOUS_MAPPING,
    SCHEMA_VERSION,
    analyze_swarm_debate,
    validate_role_routing,
)


def _sample_real_swarm_run(*, status: str = 'completed', history_count: int = 2) -> dict:
    """Build a realistic WorkSwarm run record matching lunheng_agentic_swarm_flow.py output."""
    events = [{'kind': 'phase_started', 'label': '多角色盲审'}]
    if history_count >= 2:
        events.append({'kind': 'human_replied', 'label': 'author_revision'})
    return {
        'schema_version': 'lunheng.workswarm.agentic.v1',
        'run_id': 'lhs_a1b2c3d4e5f60718293a4b5c6d7e8f90',
        'status': status,
        'mock_mode': False,
        'history': [{'version': idx + 1} for idx in range(history_count)],
        'events': events,
        'swarm_panel': {
            'orchestration': 'workswarm-dual-track-swarmflow',
            'model': 'deepseek-v4.1-flash',
            'facts_hash': 'sha256:test_facts_hash',
            'blind_roles': [
                {'id': 'methodology', 'name': '方法学与实验设计审查员', 'status': 'completed', 'accepted': 1, 'rejected': 0},
                {'id': 'statistics', 'name': '统计推断审查员', 'status': 'completed', 'accepted': 1, 'rejected': 0},
                {'id': 'domain_scope', 'name': '领域合理性与主张边界审查员', 'status': 'completed', 'accepted': 1, 'rejected': 0},
                {'id': 'reporting', 'name': '表述与可复现性审查员', 'status': 'completed', 'accepted': 0, 'rejected': 1},
            ],
            'gate_stats': {'total': 4, 'passed': 3, 'rejected_unbound': 1},
            'verified_findings': [
                {
                    'id': 'sp_1',
                    'role_id': 'methodology',
                    'role_name': '方法学与实验设计审查员',
                    'title': '训练集与测试集去重流程缺失',
                    'severity': 'high',
                    'paragraph_id': 'P2',
                    'quote': 'We evaluate our classifier on 1,200 test samples from Clinic A.',
                    'reason': '未交代重复患者记录清洗步骤。',
                    'suggested_action': '在方法节补充按受试者 ID 分组切分的说明。',
                    'verdict': 'pass',
                    'status': 'corroborated',
                    'votes': [
                        {'role_id': 'statistics', 'role_name': '统计推断审查员', 'decision': 'pass', 'feedback': '同意补充独立划分说明。'},
                        {'role_id': 'reporting', 'role_name': '表述与可复现性审查员', 'decision': 'pass', 'feedback': '同意，有助于复现实验切分。'},
                    ],
                },
            ],
            'disputed_findings': [
                {
                    'id': 'sp_2',
                    'role_id': 'statistics',
                    'role_name': '统计推断审查员',
                    'title': 'large test 与 small test 样本数冲突判定',
                    'severity': 'high',
                    'paragraph_id': 'PG1-P63',
                    'quote': 'Our large test encompasses 3,733 pairs of documents for 1,597 articles and our small test encompasses 1,062 pairs of documents for 468 articles.',
                    'reason': '同段出现 3,733 与 1,062 两个测试样本量。',
                    'suggested_action': '请确认是否分属不同规模测试划分。',
                    'verdict': 'fail',
                    'status': 'disputed',
                    'votes': [
                        {'role_id': 'methodology', 'role_name': '方法学与实验设计审查员', 'decision': 'pass', 'feedback': '建议在表中明确列出两个测试子集。'},
                        {'role_id': 'reporting', 'role_name': '表述与可复现性审查员', 'decision': 'pass', 'feedback': '建议补充划分口径说明。'},
                        {'role_id': 'domain_scope', 'role_name': '领域合理性与主张边界审查员', 'decision': 'fail', 'feedback': '原句已用 large test 与 small test 明确限定，不是同一集合的统计矛盾。'},
                    ],
                },
                {
                    'id': 'sp_3',
                    'role_id': 'domain_scope',
                    'role_name': '领域合理性与主张边界审查员',
                    'title': '跨语种泛化边界警示',
                    'severity': 'medium',
                    'paragraph_id': 'P9',
                    'quote': 'All benchmarks are collected from English NLP proceedings.',
                    'reason': '实验仅覆盖英文 NLP 语料，结论不应外推至多语种科学文献。',
                    'suggested_action': '限定结论适用语种。',
                    'verdict': 'fail',
                    'status': 'disputed',
                    'votes': [
                        {'role_id': 'methodology', 'role_name': '方法学与实验设计审查员', 'decision': 'fail', 'feedback': '本文摘要已明确任务范围，不存在过度外推。'},
                        {'role_id': 'statistics', 'role_name': '统计推断审查员', 'decision': 'fail', 'feedback': '未见统计推断越界表述。'},
                    ],
                },
            ],
            'rejected_proposals': [
                {
                    'id': 'rej_1',
                    'role_id': 'reporting',
                    'role_name': '表述与可复现性审查员',
                    'title': '捏造的跨院 99.98% 准确率引文',
                    'paragraph_id': 'P1',
                    'quote': 'Our model achieved 99.98% zero-shot accuracy across 50 unseen hospital cohorts.',
                    'reason_code': 'span_unbound',
                },
            ],
            'budget': {'total': 24000, 'spent': 11840, 'remaining': 12160, 'capped': False},
        },
    }


class TestDebateMatrix(unittest.TestCase):
    def test_offline_demo_fixture_fallback_zero_network(self):
        with patch.object(socket, 'create_connection', side_effect=AssertionError('network call forbidden')):
            for empty_input in (None, {}, {'run_data': None}):
                res = analyze_swarm_debate(empty_input)
                self.assertEqual(res['schema_version'], SCHEMA_VERSION)
                self.assertTrue(res['is_demo_fixture'])
                self.assertEqual([r['id'] for r in res['roles']], list(CANONICAL_ROLE_IDS))

                outcomes = {row['lunheng_outcome'] for row in res['matrix_rows']}
                self.assertEqual(outcomes, {'VERIFIED', 'DISPUTED_PRESERVED', 'QUARANTINED'})

                quotes_blob = ' '.join(row['quote_excerpt'] for row in res['matrix_rows'])
                self.assertIn('3,733', quotes_blob)
                self.assertIn('1,062', quotes_blob)
                self.assertIn('92.4%', quotes_blob)

                cf = res['counterfactual_summary']
                self.assertEqual(cf['hallucinations_leaked_under_naive'], 1)
                self.assertEqual(cf['hallucinations_blocked_by_lunheng'], 1)
                self.assertEqual(cf['dissents_preserved_by_lunheng'], 2)
                self.assertEqual(cf['dissents_suppressed_under_naive'], 2)
                self.assertEqual(cf['vetoes_overruled_under_naive'], 1)
                self.assertEqual(cf['minority_proposals_dropped_under_naive'], 1)
                self.assertEqual(cf['dissents_preserved_under_naive'], 0)
                self.assertGreater(cf['human_wal_recompute_saved'], 0)

                notice = res['honesty_notice']
                self.assertIn('独立人类', notice)
                self.assertIn('异构多厂商', notice)

    def test_parse_real_swarm_run_payload_verified_disputed_quarantined(self):
        run_data = _sample_real_swarm_run(status='completed', history_count=2)
        res = analyze_swarm_debate(run_data)

        self.assertFalse(res['is_demo_fixture'])
        self.assertEqual(res['run_meta']['run_id'], run_data['run_id'])
        self.assertEqual(res['run_meta']['model'], 'deepseek-v4.1-flash')
        self.assertEqual(len(res['matrix_rows']), 4)

        by_id = {row['finding_id']: row for row in res['matrix_rows']}

        # Verified row: author methodology + statistics + reporting support, domain_scope abstain
        row_v = by_id['sp_1']
        self.assertEqual(row_v['gate_status'], 'passed')
        self.assertEqual(row_v['author_role'], 'methodology')
        self.assertEqual(row_v['votes'], {
            'methodology': 'support',
            'statistics': 'support',
            'domain_scope': 'abstain',
            'reporting': 'support',
        })
        self.assertEqual(row_v['lunheng_outcome'], 'VERIFIED')
        self.assertEqual(row_v['naive_majority_outcome'], 'PASSED_CONSENSUS')

        # Quarantined row: reporting span_unbound -> author quarantined, peers abstain
        row_q = by_id['rej_1']
        self.assertEqual(row_q['gate_status'], 'span_unbound')
        self.assertEqual(row_q['votes'], {
            'methodology': 'abstain',
            'statistics': 'abstain',
            'domain_scope': 'abstain',
            'reporting': 'quarantined',
        })
        self.assertEqual(row_q['lunheng_outcome'], 'QUARANTINED')
        self.assertEqual(row_q['naive_majority_outcome'], 'LEAKED_HALLUCINATION')

        # WAL recompute savings: 4 blind roles + (2 + 3 + 2) verify votes = 11 LLM calls reused
        cf = res['counterfactual_summary']
        self.assertTrue(cf['wal_resume_detected'])
        self.assertEqual(cf['human_wal_recompute_saved'], 11)
        self.assertEqual(cf['human_wal_tokens_saved'], 11840)
        self.assertEqual(cf['hallucinations_leaked_under_naive'], 1)
        self.assertEqual(cf['hallucinations_blocked_by_lunheng'], 1)

    def test_counterfactual_three_support_one_veto_math(self):
        """3 support + 1 fail veto -> Naive suppresses dissent, LunHeng preserves DISPUTED_PRESERVED."""
        run_data = {
            'run_id': 'lhs_00000000000000000000000000000001',
            'status': 'completed',
            'history': [{'v': 1}],
            'swarm_panel': {
                'blind_roles': [
                    {'id': rid, 'status': 'completed', 'accepted': 1 if rid == 'statistics' else 0, 'rejected': 0}
                    for rid in CANONICAL_ROLE_IDS
                ],
                'verified_findings': [],
                'disputed_findings': [
                    {
                        'id': 'veto_3v1',
                        'role_id': 'statistics',
                        'title': '3 支持 vs 1 否决反事实用例',
                        'paragraph_id': 'PG1-P63',
                        'quote': 'Our large test encompasses 3,733 pairs of documents',
                        'reason': '疑似样本量冲突。',
                        'verdict': 'fail',
                        'status': 'disputed',
                        'votes': [
                            {'role_id': 'methodology', 'decision': 'pass', 'feedback': '同意提示。'},
                            {'role_id': 'reporting', 'decision': 'pass', 'feedback': '同意提示。'},
                            {'role_id': 'domain_scope', 'decision': 'fail', 'feedback': '一票否决：存在 large/small 限定词。'},
                        ],
                    },
                ],
                'rejected_proposals': [],
                'budget': {'total': 24000, 'spent': 3200, 'remaining': 20800, 'capped': False},
            },
        }
        res = analyze_swarm_debate(run_data)
        self.assertFalse(res['is_demo_fixture'])
        self.assertEqual(len(res['matrix_rows']), 1)

        row = res['matrix_rows'][0]
        self.assertEqual(row['vote_tally']['support'], 3)
        self.assertEqual(row['vote_tally']['veto_fail'], 1)
        self.assertEqual(row['votes']['domain_scope'], 'veto_fail')
        self.assertEqual(row['lunheng_outcome'], 'DISPUTED_PRESERVED')
        self.assertEqual(row['naive_majority_outcome'], 'PASSED_SUPPRESSED_DISSENT')

        cf = res['counterfactual_summary']
        self.assertEqual(cf['dissents_suppressed_under_naive'], 1)
        self.assertEqual(cf['vetoes_overruled_under_naive'], 1)
        self.assertEqual(cf['minority_proposals_dropped_under_naive'], 0)
        self.assertEqual(cf['dissents_preserved_by_lunheng'], 1)
        self.assertEqual(cf['dissents_preserved_under_naive'], 0)

    def test_counterfactual_one_support_two_veto_rejected_under_naive(self):
        run_data = _sample_real_swarm_run(status='awaiting_author', history_count=1)
        res = analyze_swarm_debate(run_data)
        by_id = {row['finding_id']: row for row in res['matrix_rows']}

        row_1v2 = by_id['sp_3']
        self.assertEqual(row_1v2['vote_tally']['support'], 1)
        self.assertEqual(row_1v2['vote_tally']['veto_fail'], 2)
        self.assertEqual(row_1v2['vote_tally']['abstain'], 1)
        self.assertEqual(row_1v2['lunheng_outcome'], 'DISPUTED_PRESERVED')
        self.assertEqual(row_1v2['naive_majority_outcome'], 'REJECTED')

        # While awaiting_author (not resumed yet), actual saved recompute is 0, projected is 11.
        cf = res['counterfactual_summary']
        self.assertFalse(cf['wal_resume_detected'])
        self.assertEqual(cf['human_wal_recompute_saved'], 0)
        self.assertEqual(cf['human_wal_recompute_saved_on_resume'], 11)
        self.assertEqual(cf['human_wal_tokens_saved'], 0)

    def test_role_alias_normalization_in_payload_and_routing(self):
        run_data = {
            'swarm_panel': {
                'disputed_findings': [],
                'verified_findings': [
                    {
                        'id': 'alias_row',
                        'role_id': 'scope',
                        'title': '别名角色测试',
                        'paragraph_id': 'P1',
                        'quote': 'Exact verbatim quote from paragraph one.',
                        'votes': [
                            {'role_id': 'references', 'decision': 'pass', 'feedback': '已核对。'},
                        ],
                    },
                ],
                'rejected_proposals': [],
            },
        }
        res = analyze_swarm_debate(run_data)
        row = res['matrix_rows'][0]
        self.assertEqual(row['author_role'], 'domain_scope')
        self.assertEqual(row['votes']['domain_scope'], 'support')
        self.assertEqual(row['votes']['reporting'], 'support')
        self.assertEqual(row['lunheng_outcome'], 'VERIFIED')

        routing = validate_role_routing({
            'methodology': 'deepseek-official',
            'statistics': 'modelarts-maas',
            'scope': 'dashscope-qwen',
            'references': 'anthropic-claude',
        })
        self.assertTrue(routing['valid'])
        self.assertEqual(routing['normalized_mapping'], {
            'methodology': 'deepseek-official',
            'statistics': 'modelarts-maas',
            'domain_scope': 'dashscope-qwen',
            'reporting': 'anthropic-claude',
        })
        self.assertEqual(routing['distinct_vendors'], 4)
        self.assertEqual(routing['bias_mitigation_level'], 'high_diversity')

    def test_validate_role_routing_valid_presets_and_diversity_levels(self):
        # Verify all required vendor categories exist in catalog
        vendors = {p['vendor'] for p in HETEROGENEOUS_PROVIDER_PRESETS}
        for required_vendor in (
            'DeepSeek',
            'Huawei ModelArts',
            'DashScope Qwen',
            'MiniMax',
            'Anthropic Claude',
            'Local Deterministic Only',
        ):
            self.assertIn(required_vendor, vendors)

        # Recommended 4-vendor heterogeneous mapping
        rec = validate_role_routing(RECOMMENDED_HETEROGENEOUS_MAPPING)
        self.assertTrue(rec['valid'])
        self.assertEqual(rec['distinct_vendors'], 4)
        self.assertEqual(rec['heterogeneity_score'], 1.0)
        self.assertEqual(rec['bias_mitigation_level'], 'high_diversity')
        self.assertIsNone(rec['warning'])

        # Homogeneous single-vendor mapping triggers honesty warning
        homo = validate_role_routing({
            'methodology': 'deepseek-official',
            'statistics': 'deepseek-zen',
            'domain_scope': 'deepseek-official',
            'reporting': 'deepseek-zen',
        })
        self.assertTrue(homo['valid'])
        self.assertEqual(homo['distinct_vendors'], 1)
        self.assertEqual(homo['bias_mitigation_level'], 'homogeneous_single_vendor')
        self.assertIsNotNone(homo['warning'])
        self.assertIn('DeepSeek', homo['warning'])

        # Deterministic only
        det = validate_role_routing({rid: 'local-deterministic' for rid in CANONICAL_ROLE_IDS})
        self.assertTrue(det['valid'])
        self.assertEqual(det['distinct_vendors'], 0)
        self.assertEqual(det['active_llm_roles'], 0)
        self.assertEqual(det['bias_mitigation_level'], 'deterministic_only')

        # Partial mapping allowed only when allow_partial=True
        partial = validate_role_routing({'methodology': 'modelarts-maas'}, allow_partial=True)
        self.assertTrue(partial['valid'])
        self.assertEqual(partial['normalized_mapping']['methodology'], 'modelarts-maas')
        self.assertEqual(partial['normalized_mapping']['statistics'], 'local-deterministic')

    def test_validate_role_routing_invalid_and_secret_rejection(self):
        # Non-dict / empty / missing roles
        self.assertFalse(validate_role_routing(None)['valid'])
        self.assertFalse(validate_role_routing(['deepseek-official'])['valid'])
        self.assertFalse(validate_role_routing({})['valid'])
        self.assertFalse(validate_role_routing({'methodology': 'deepseek-official'})['valid'])

        # Unknown role
        bad_role = validate_role_routing({
            'methodology': 'deepseek-official',
            'statistics': 'modelarts-maas',
            'domain_scope': 'dashscope-qwen',
            'rogue_role': 'minimax-anthropic',
        })
        self.assertFalse(bad_role['valid'])
        self.assertTrue(any('未知盲审角色' in err for err in bad_role['errors']))

        # Unknown preset
        bad_preset = validate_role_routing({
            'methodology': 'unknown-cloud-llm',
            'statistics': 'modelarts-maas',
            'domain_scope': 'dashscope-qwen',
            'reporting': 'minimax-anthropic',
        })
        self.assertFalse(bad_preset['valid'])
        self.assertTrue(any('未注册的厂商预设' in err for err in bad_preset['errors']))

        # Conflicting aliases for the same canonical role
        conflict_alias = validate_role_routing({
            'methodology': 'deepseek-official',
            'statistics': 'modelarts-maas',
            'scope': 'dashscope-qwen',
            'domain_scope': 'minimax-anthropic',
            'reporting': 'minimax-anthropic',
        })
        self.assertFalse(conflict_alias['valid'])

        # Secret key or secret token must be rejected AND never echoed back
        secret_token = 'sk-supersecret1234567890abcdef'
        with_secret_key = validate_role_routing({
            'methodology': 'deepseek-official',
            'statistics': 'modelarts-maas',
            'domain_scope': 'dashscope-qwen',
            'reporting': 'minimax-anthropic',
            'api_key': secret_token,
        })
        self.assertFalse(with_secret_key['valid'])
        self.assertNotIn(secret_token, ' '.join(with_secret_key['errors']))

        with_secret_val = validate_role_routing({
            'methodology': secret_token,
            'statistics': 'modelarts-maas',
            'domain_scope': 'dashscope-qwen',
            'reporting': 'minimax-anthropic',
        })
        self.assertFalse(with_secret_val['valid'])
        self.assertNotIn(secret_token, ' '.join(with_secret_val['errors']))

    def test_wrapper_payload_and_secret_redaction(self):
        secret_token = 'sk-leaktest9876543210xyz'
        run_data = _sample_real_swarm_run()
        run_data['swarm_panel']['verified_findings'][0]['reason'] = f'debug header Bearer {secret_token}'
        res = analyze_swarm_debate({
            'run_data': run_data,
            'role_routing': {
                'methodology': 'deepseek-official',
                'statistics': 'modelarts-maas',
                'domain_scope': 'dashscope-qwen',
                'reporting': 'anthropic-claude',
            },
        })
        self.assertFalse(res['is_demo_fixture'])
        self.assertEqual(res['heterogeneous_routing']['active_mapping']['reporting'], 'anthropic-claude')
        self.assertTrue(res['heterogeneous_routing']['validation']['valid'])
        row_v = next(r for r in res['matrix_rows'] if r['finding_id'] == 'sp_1')
        self.assertNotIn(secret_token, row_v['reason'])
        self.assertIn('[REDACTED]', row_v['reason'])

    def test_tie_vote_two_support_two_veto_preserves_dispute(self):
        run_data = {
            'run_id': 'lhs_00000000000000000000000000000002',
            'status': 'completed',
            'swarm_panel': {
                'disputed_findings': [
                    {
                        'id': 'tie_2v2',
                        'role_id': 'methodology',
                        'title': '2 支持 vs 2 否决平局分歧',
                        'paragraph_id': 'P4',
                        'quote': 'Validation metrics are averaged across three random seeds.',
                        'votes': [
                            {'role_id': 'statistics', 'decision': 'pass', 'feedback': '需要补充标准差。'},
                            {'role_id': 'domain_scope', 'decision': 'fail', 'feedback': '附录已报告置信区间。'},
                            {'role_id': 'reporting', 'decision': 'fail', 'feedback': '表 3 含方差栏。'},
                        ],
                    },
                ],
                'verified_findings': [],
                'rejected_proposals': [],
            },
        }
        res = analyze_swarm_debate(run_data)
        row = res['matrix_rows'][0]
        self.assertEqual(row['vote_tally']['support'], 2)
        self.assertEqual(row['vote_tally']['veto_fail'], 2)
        self.assertEqual(row['lunheng_outcome'], 'DISPUTED_PRESERVED')
        self.assertEqual(row['naive_majority_outcome'], 'REJECTED')
        self.assertEqual(res['counterfactual_summary']['dissents_preserved_by_lunheng'], 1)
        self.assertEqual(res['counterfactual_summary']['dissents_suppressed_under_naive'], 1)

    def test_bare_swarm_panel_dict_votes_and_explicit_wal_stats(self):
        bare_panel = {
            'status': 'completed',
            'wal_stats': {'resumed': True, 'recompute_saved': 9, 'tokens_saved': 4500},
            'verified_findings': [
                {
                    'id': 'dict_v1',
                    'author_role': 'methodology',
                    'title': '字典投票结构解析',
                    'paragraph_id': 'P2',
                    'quote': 'All splits were frozen prior to model selection.',
                    'votes': {
                        'statistics': {'decision': 'pass', 'feedback': '复核通过。'},
                        'scope': 'pass',
                        'references': 'abstain',
                    },
                },
            ],
            'disputed_findings': [],
            'rejected_proposals': [
                {
                    'id': 'rej_unknown_p',
                    'role_id': 'statistics',
                    'title': '不存在段落的越界引文',
                    'paragraph_id': 'P999',
                    'quote': 'Fabricated paragraph claim.',
                    'reason_code': 'unknown_paragraph',
                },
            ],
        }
        res = analyze_swarm_debate(bare_panel)
        self.assertFalse(res['is_demo_fixture'])
        by_id = {r['finding_id']: r for r in res['matrix_rows']}
        self.assertEqual(by_id['dict_v1']['votes']['domain_scope'], 'support')
        self.assertEqual(by_id['dict_v1']['votes']['reporting'], 'abstain')
        self.assertEqual(by_id['rej_unknown_p']['gate_status'], 'span_unbound')
        self.assertEqual(by_id['rej_unknown_p']['gate_reason_code'], 'unknown_paragraph')
        self.assertEqual(by_id['rej_unknown_p']['lunheng_outcome'], 'QUARANTINED')
        self.assertEqual(by_id['rej_unknown_p']['naive_majority_outcome'], 'LEAKED_HALLUCINATION')
        self.assertEqual(res['counterfactual_summary']['human_wal_recompute_saved'], 9)
        self.assertEqual(res['counterfactual_summary']['human_wal_tokens_saved'], 4500)
        self.assertTrue(res['counterfactual_summary']['wal_resume_detected'])

    def test_empty_real_swarm_panel_is_not_demo_fixture(self):
        real_empty = {
            'run_id': 'lhs_00000000000000000000000000000003',
            'status': 'completed',
            'swarm_panel': {
                'blind_roles': [],
                'verified_findings': [],
                'disputed_findings': [],
                'rejected_proposals': [],
                'budget': {'total': 24000, 'spent': 600, 'remaining': 23400, 'capped': False},
            },
        }
        res = analyze_swarm_debate(real_empty)
        self.assertFalse(res['is_demo_fixture'])
        self.assertEqual(res['matrix_rows'], [])
        self.assertEqual(res['counterfactual_summary']['total_candidates'], 0)
        self.assertEqual(res['counterfactual_summary']['hallucinations_blocked_by_lunheng'], 0)
        self.assertEqual(res['counterfactual_summary']['dissents_preserved_by_lunheng'], 0)


if __name__ == '__main__':
    unittest.main()
