"""同一真实工程经 Core、SwarmFlow、FastMCP 与桌面 MCP 的端到端验收。"""
import asyncio
import tempfile
import unittest
from pathlib import Path

from prototype import engine
from prototype.desktop_integrations import run_client_session
from prototype.ingest import ingest_document
from prototype.jiuwen_adapter import run_rebuttal, run_review
from prototype.jiuwen_swarm import WorkSwarmRunner


ROOT = Path(__file__).resolve().parents[2]
PROJECT = ROOT / 'prototype/data/real_sources/dev/2105-03011'
TARGET = 'ledger.table_conflict.accuracy.test.auditprobe'


def document(name):
    path = PROJECT / name
    return ingest_document(path.name, path.read_bytes())['document']


class RealSourceWorkflowTests(unittest.TestCase):
    def test_real_core_graph_rechecks_the_same_project(self):
        defect, repaired = document('mutated.zip'), document('repaired.zip')
        initial = asyncio.run(run_review(defect))
        self.assertTrue(any(item['id'] == TARGET and item['status'] == 'confirmed'
                            for item in initial['findings']))
        result = asyncio.run(run_rebuttal(initial, repaired, '修复合成探针。'))
        self.assertIn(TARGET, result['rebuttal']['closed_ids'])
        self.assertTrue(engine.verify_review(result))

    def test_native_swarmflow_pauses_restarts_and_recover_the_project(self):
        with tempfile.TemporaryDirectory() as folder:
            runner = WorkSwarmRunner(folder)
            started = runner.start(document('mutated.zip'))
            self.assertEqual(started['status'], 'awaiting_author')
            restored = WorkSwarmRunner(folder).get(started['run_id'])
            self.assertEqual(restored['pending']['correlation_id'], started['pending']['correlation_id'])
            done = WorkSwarmRunner(folder).resume(
                started['run_id'], started['pending']['correlation_id'],
                '修复合成探针。', document('repaired.zip'),
            )
            self.assertEqual(done['status'], 'completed')
            self.assertIn(TARGET, done['review']['rebuttal']['closed_ids'])
            self.assertEqual(done['runtime']['model_calls'], 0)

    def test_fastmcp_stdio_matches_direct_ledger_after_invalid_input(self):
        from fastmcp import Client
        from fastmcp.client.transports import StdioTransport
        from fastmcp.exceptions import ToolError
        import sys

        transport = StdioTransport(command=sys.executable,
                                   args=['-B', '-X', 'utf8', str(ROOT / 'tools/serve_mcp.py')],
                                   cwd=str(ROOT), keep_alive=False)

        async def call():
            async with Client(transport, init_timeout=60, timeout=120) as client:
                with self.assertRaises(ToolError):
                    await client.call_tool('lunheng_check_numeric_consistency', {'input': {}})
                response = await client.call_tool('lunheng_check_numeric_consistency',
                                                  {'input': document('mutated.zip')})
                return response.structured_content

        actual = asyncio.run(call())
        expected = engine.audit_role('ledger', document('mutated.zip'))
        self.assertEqual(engine.digest(actual), engine.digest(expected))
        self.assertTrue(any(anchor.get('source_path') == 'lh_audit_probe.tex'
                            for item in actual['findings'] for anchor in item.get('anchors', [])))

    def test_native_mcp_stdio_matches_direct_ledger_after_invalid_input(self):
        with tempfile.TemporaryDirectory() as folder:
            responses = run_client_session(folder, [
                ('tools/call', {'name': 'lunheng_check_numeric_consistency', 'arguments': {'input': {}}}),
                ('tools/call', {'name': 'lunheng_check_numeric_consistency',
                                'arguments': {'input': document('mutated.zip')}}),
            ])
            self.assertTrue(responses[0]['isError'])
        actual = responses[1]['structuredContent']
        expected = engine.audit_role('ledger', document('mutated.zip'))
        self.assertEqual(engine.digest(actual), engine.digest(expected))


if __name__ == '__main__':
    unittest.main()
