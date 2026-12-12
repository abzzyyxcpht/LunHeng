"""TDD tests for dual-track WorkSwarm SwarmFlow (map_parallel + parallel/agent + verify + human WAL)."""
import tempfile
import unittest
import os
from pathlib import Path
from unittest.mock import patch

import prototype  # noqa: F401
from prototype.engine import sample_input, sample_revision
from prototype.jiuwen_swarm import AgenticSwarmRunner, runtime_status


class AgenticSwarmFlowTests(unittest.TestCase):
    def test_runtime_identity_does_not_report_rule_worker_network_or_model_usage(self):
        from prototype import swarm_agentic_worker
        shared = {'available': True, 'workswarm_version': None, 'openjiuwen_version': '0.1.19',
                  'python_version': '3.13.9', 'implementation': 'openjiuwen.agent_teams.workflow.engine',
                  'integration': 'portable-native-swarmflow', 'model_calls': 0,
                  'network_access': 'external-disabled; loopback-only for asyncio IPC'}
        for configured in (False, True):
            with self.subTest(configured=configured), patch.dict(os.environ, {}, clear=True), \
                    patch.object(swarm_agentic_worker, '_sdk'), \
                    patch('prototype.swarm_worker.runtime_info', return_value=shared):
                if configured:
                    os.environ['LUNHENG_SWARM_API_KEY'] = 'synthetic-test-value'
                identity = swarm_agentic_worker.runtime_info()
                self.assertEqual(identity['openjiuwen_version'], '0.1.19')
                self.assertEqual(identity['integration'], 'portable-native-swarmflow')
                self.assertNotIn('model_calls', identity)
                self.assertNotIn('network_access', identity)

    def test_dual_track_swarm_pause_veto_and_wal_resume(self):
        if not runtime_status(refresh=True).get('available'):
            self.skipTest('WorkSwarm environment unavailable')
        with tempfile.TemporaryDirectory() as tmp:
            runner = AgenticSwarmRunner(storage_root=Path(tmp))
            started = runner.start(sample_input(), mock_mode=True)
            self.assertEqual(started['status'], 'awaiting_author')
            self.assertIn('review', started)
            self.assertIn('swarm_panel', started)
            panel = started['swarm_panel']
            self.assertEqual(panel['orchestration'], 'workswarm-dual-track-swarmflow')
            self.assertGreaterEqual(panel['gate_stats']['passed'], 1)
            self.assertGreaterEqual(panel['gate_stats']['rejected_unbound'], 1)
            self.assertGreaterEqual(len(panel['disputed_findings']), 1)
            self.assertTrue(panel['caveat'])
            self.assertIn('budget', panel)

            loaded = runner.get(started['run_id'])
            self.assertEqual(loaded['status'], 'awaiting_author')
            self.assertEqual(loaded['run_id'], started['run_id'])

            resumed = runner.resume(
                started['run_id'],
                started['pending']['correlation_id'],
                '已修正样本重复并更新准确率报告与范围表述',
                document=sample_revision(),
            )
            self.assertEqual(resumed['status'], 'completed')
            self.assertEqual(len(resumed['history']), 2)
            self.assertIsNone(resumed['pending'])


if __name__ == '__main__':
    unittest.main()
