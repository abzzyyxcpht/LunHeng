"""TDD tests for openJiuwen ReActAgent Evidence Investigator & 6 native LocalFunction tools."""
import asyncio
import unittest

import prototype  # noqa: F401
from prototype.engine import review, sample_input
from prototype.jiuwen_investigator import (
    TOOL_NAMES,
    build_investigator_tools,
    investigate_workspace,
)


class JiuwenInvestigatorTests(unittest.TestCase):
    def test_zero_key_falls_back_cleanly_to_deterministic_mode(self):
        doc = sample_input()
        rev = review(doc)
        res = investigate_workspace(
            '帮我定位尚未解决的问题',
            {'review': rev, 'history': [rev]},
            allow_model=False,
        )
        self.assertEqual(res['mode'], 'local-deterministic-fallback')
        self.assertEqual(res['rail_audit']['authority_violations'], 0)
        self.assertIsInstance(res['trace'], list)
        self.assertGreaterEqual(len(res['trace']), 1)

    def test_six_openjiuwen_tools_enforce_verbatim_patch_verification(self):
        doc = sample_input()
        rev = review(doc)
        p0 = doc['manuscript']['paragraphs'][0]
        tools, collector = build_investigator_tools(doc, review=rev)
        self.assertEqual(tuple(t.card.name for t in tools), TOOL_NAMES)

        inspect_tool = next(t for t in tools if t.card.name == 'inspect_manuscript_span')
        span = asyncio.run(inspect_tool.invoke({'paragraph_id': p0['id'], 'window': 1}))
        self.assertTrue(span['found'])
        self.assertEqual(span['paragraph']['id'], p0['id'])

        facts_tool = next(t for t in tools if t.card.name == 'compute_verified_facts')
        facts = asyncio.run(facts_tool.invoke({}))
        self.assertIn('facts_hash', facts)

        patch_tool = next(t for t in tools if t.card.name == 'propose_verbatim_patch')
        ok = asyncio.run(patch_tool.invoke({
            'paragraph_id': p0['id'],
            'target_quote': p0['text'][:24],
            'replacement_text': p0['text'][:24] + ' (scoped)',
            'rationale': '明确范围限定',
        }))
        self.assertTrue(ok['verified'])
        self.assertEqual(len(collector['patches']), 1)

        bad = asyncio.run(patch_tool.invoke({
            'paragraph_id': p0['id'],
            'target_quote': '完全捏造的引文片段测试',
            'replacement_text': 'x',
            'rationale': 'test',
        }))
        self.assertFalse(bad['verified'])
        self.assertEqual(bad['reason_code'], 'span_unbound')

    def test_injected_agent_runner_audits_citations_and_preserves_verified_only(self):
        doc = sample_input()
        rev = review(doc)
        p0 = doc['manuscript']['paragraphs'][0]
        real_quote = p0['text'][:24]

        async def fake_runner(agent, rail, query, collector):
            collector['patches'].append({
                'paragraph_id': p0['id'],
                'target_quote': real_quote,
                'replacement_text': real_quote + ' [updated]',
                'rationale': '与实验记录口径对齐',
                'verified': True,
            })
            return {
                'output': (
                    '{"answer": "已核对首段表述，请核实实验范围。", '
                    f'"citations": [{{"paragraph_id": "{p0["id"]}", "quote": "{real_quote}"}}, '
                    f'{{"paragraph_id": "{p0["id"]}", "quote": "不存在的捏造引文内容"}}]}}'
                )
            }

        res = investigate_workspace(
            '请调查首段问题并给出修订建议',
            {'review': rev, 'history': [rev]},
            allow_model=True,
            config={
                'provider': 'OpenAI-Compatible',
                'protocol': 'openai',
                'base_url': 'https://opencode.ai/zen/go',
                'model': 'deepseek-v4.1-flash',
            },
            api_key='offline-test-key',
            agent_runner=fake_runner,
        )
        self.assertEqual(res['mode'], 'openjiuwen-react-agent')
        self.assertEqual(res['rail_audit']['citations_verified'], 1)
        self.assertEqual(res['rail_audit']['citations_rejected'], 1)
        self.assertEqual(len(res['citations']), 1)
        self.assertEqual(len(res['rejected_citations']), 1)
        self.assertEqual(len(res['patches']), 1)


if __name__ == '__main__':
    unittest.main()
