"""TDD tests for openJiuwen VerbatimEvidenceRail (framework-level AgentRail guardrail)."""
import asyncio
import unittest
from types import SimpleNamespace

import prototype  # noqa: F401
from openjiuwen.core.single_agent.rail import (
    AgentCallbackContext,
    AgentRail,
    InvokeInputs,
    ModelCallInputs,
    ToolCallInputs,
)
from prototype.engine import sample_input
from prototype.jiuwen_rails import (
    VerbatimEvidenceRail,
    check_authority_boundary,
    verify_verbatim_citation,
)


class JiuwenRailsTests(unittest.TestCase):
    def test_rail_inherits_openjiuwen_agent_rail(self):
        doc = sample_input()
        rail = VerbatimEvidenceRail(doc, allowed_tools={'inspect_manuscript_span'}, max_tool_calls=3)
        self.assertIsInstance(rail, AgentRail)

    def test_verbatim_citation_verifies_exact_substring_and_rejects_fabricated(self):
        doc = sample_input()
        p0 = doc['manuscript']['paragraphs'][0]
        quote = p0['text'][:24]
        ok = verify_verbatim_citation(doc, p0['id'], quote)
        self.assertTrue(ok['verified'])
        self.assertEqual(ok['paragraph_id'], p0['id'])
        self.assertEqual(ok['quote'], quote)

        bad = verify_verbatim_citation(doc, p0['id'], '这段文字完全不存在于当前冻结原稿中')
        self.assertFalse(bad['verified'])
        self.assertEqual(bad['reason_code'], 'span_unbound')

        missing_p = verify_verbatim_citation(doc, 'NON_EXISTENT_PARA', quote)
        self.assertFalse(missing_p['verified'])
        self.assertEqual(missing_p['reason_code'], 'unknown_paragraph')

    def test_before_tool_call_enforces_whitelist_and_step_budget(self):
        doc = sample_input()
        rail = VerbatimEvidenceRail(doc, allowed_tools={'inspect_manuscript_span'}, max_tool_calls=1)

        # Disallowed tool triggers immediate force-finish and authority violation count
        bad_ctx = AgentCallbackContext(
            agent=SimpleNamespace(),
            inputs=ToolCallInputs(tool_name='close_deterministic_ticket', tool_args={'id': 'f1'}),
        )
        asyncio.run(rail.before_tool_call(bad_ctx))
        self.assertTrue(bad_ctx.has_force_finish_request)
        self.assertEqual(rail.summary()['rail_audit']['authority_violations'], 1)

        # First allowed call succeeds
        ok_ctx = AgentCallbackContext(
            agent=SimpleNamespace(),
            inputs=ToolCallInputs(tool_name='inspect_manuscript_span', tool_args={'paragraph_id': 'p1'}),
        )
        asyncio.run(rail.before_tool_call(ok_ctx))
        self.assertFalse(ok_ctx.has_force_finish_request)
        asyncio.run(rail.after_tool_call(AgentCallbackContext(
            agent=SimpleNamespace(),
            inputs=ToolCallInputs(tool_name='inspect_manuscript_span', tool_args={'paragraph_id': 'p1'},
                                  tool_result={'ok': True}),
        )))

        # Exceeding max_tool_calls triggers force-finish guard
        over_ctx = AgentCallbackContext(
            agent=SimpleNamespace(),
            inputs=ToolCallInputs(tool_name='inspect_manuscript_span', tool_args={'paragraph_id': 'p2'}),
        )
        asyncio.run(rail.before_tool_call(over_ctx))
        self.assertTrue(over_ctx.has_force_finish_request)
        self.assertEqual(rail.summary()['rail_audit']['tool_calls'], 1)

    def test_after_model_call_captures_usage_and_context_budget(self):
        doc = sample_input()
        rail = VerbatimEvidenceRail(doc, allowed_tools={'inspect_manuscript_span'})
        usage_report = SimpleNamespace(total_tokens=1234, max_tokens=16000, compressed=False)
        asyncio.run(rail.before_model_call(AgentCallbackContext(
            agent=SimpleNamespace(),
            inputs=ModelCallInputs(react_iteration=1, context_usage_report=usage_report),
            context_usage_report=usage_report,
        )))
        ai_resp = SimpleNamespace(
            content='初步核查完成',
            usage_metadata=SimpleNamespace(input_tokens=400, output_tokens=120),
        )
        asyncio.run(rail.after_model_call(AgentCallbackContext(
            agent=SimpleNamespace(),
            inputs=ModelCallInputs(react_iteration=1, response=ai_resp),
        )))
        summary = rail.summary()
        self.assertEqual(summary['usage'], {'input_tokens': 400, 'output_tokens': 120})
        self.assertEqual(summary['context_budget']['used_tokens'], 1234)
        self.assertGreaterEqual(len(summary['trace']), 1)

    def test_authority_boundary_and_audit_citations(self):
        doc = sample_input()
        p0 = doc['manuscript']['paragraphs'][0]
        rail = VerbatimEvidenceRail(doc, allowed_tools=set())
        verified, rejected = rail.audit_citations([
            {'paragraph_id': p0['id'], 'quote': p0['text'][:18]},
            {'paragraph_id': p0['id'], 'quote': '捏造的虚假引文内容测试'},
        ])
        self.assertEqual(len(verified), 1)
        self.assertEqual(len(rejected), 1)
        warnings = check_authority_boundary('本系统已自动关闭该工单，并建议直接录用本文。')
        self.assertGreaterEqual(len(warnings), 1)
        asyncio.run(rail.after_invoke(AgentCallbackContext(
            agent=SimpleNamespace(),
            inputs=InvokeInputs(query='check', result={'output': '已自动关闭该工单'}),
        )))
        self.assertGreaterEqual(rail.summary()['rail_audit']['authority_violations'], 1)


if __name__ == '__main__':
    unittest.main()
