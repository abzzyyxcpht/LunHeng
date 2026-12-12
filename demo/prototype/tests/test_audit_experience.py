"""TDD tests for auditable local experience memory & human-gated ReActAgentEvolve proposals."""
import tempfile
import unittest
from pathlib import Path

import prototype  # noqa: F401
from prototype.audit_experience import (
    AuditExperienceStore,
    build_evolved_prompt_via_operator,
    generate_evolution_proposal,
)


class AuditExperienceTests(unittest.TestCase):
    def test_experience_crud_and_human_gated_evolution_lifecycle(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = AuditExperienceStore(Path(tmp) / 'experience.sqlite3')
            exp = store.add_experience(
                'false_positive_pattern',
                'large/small 测试集规模修饰',
                'large test encompasses 3,733 ... small test encompasses 1,062',
                '比较测试集样本量时须区分 large test 与 small test 限定词，不合并为同一子集。',
                source_finding_id='ledger.count_conflict.sample.test',
            )
            self.assertEqual(exp['status'], 'approved')
            self.assertEqual(len(store.list_experiences()), 1)

            proposal = generate_evolution_proposal(
                store,
                rail_stats={'citations_rejected': 1, 'citations_checked': 4, 'tool_calls': 5},
            )
            self.assertEqual(proposal['status'], 'pending')
            self.assertIn('large/small', proposal['after_snippet'])

            # Pending proposal MUST NOT activate before explicit human approval
            _, v0 = store.active_prompt_addendum()
            self.assertEqual(v0, 0)

            approved = store.decide_proposal(proposal['id'], 'approve')
            self.assertEqual(approved['status'], 'approved')
            evolved, meta = build_evolved_prompt_via_operator('你是论衡证据调查员。', store)
            self.assertEqual(meta['operator_id'], 'react_llm')
            self.assertGreaterEqual(meta['evolution_version'], 1)
            self.assertIn('large/small', evolved)
            self.assertIn('openjiuwen', meta['engine'])

            rolled = store.decide_proposal(proposal['id'], 'rollback')
            self.assertEqual(rolled['status'], 'rolled_back')
            _, v_after = store.active_prompt_addendum()
            self.assertEqual(v_after, 0)

            self.assertTrue(store.delete_experience(exp['id']))
            self.assertEqual(len(store.list_experiences()), 0)

    def test_reject_invalid_category_and_invalid_decision(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = AuditExperienceStore(Path(tmp) / 'experience.sqlite3')
            with self.assertRaises(ValueError):
                store.add_experience('unknown_cat', 't', 'p', 'g')
            with self.assertRaises(ValueError):
                store.decide_proposal('missing-id', 'approve')


if __name__ == '__main__':
    unittest.main()
