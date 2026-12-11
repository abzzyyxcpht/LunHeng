"""Real SwarmFlow runtime integration; no provider calls or fabricated events."""
import copy
import json
import tempfile
import unittest
from pathlib import Path

from prototype import engine
from prototype.jiuwen_swarm import WorkSwarmRunner, runtime_status


class WorkSwarmIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.runtime = runtime_status()
        if not cls.runtime.get('available'):
            raise unittest.SkipTest('Isolated WorkSwarm runtime unavailable: ' + cls.runtime.get('reason', ''))

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.runner = WorkSwarmRunner(store_dir=self.root)
        self.doc = engine.sample_input()

    def tearDown(self):
        self.temp.cleanup()

    def test_start_executes_real_runtime_and_pauses_for_author(self):
        result = self.runner.start(self.doc)
        self.assertEqual(result['status'], 'awaiting_author')
        self.assertTrue(engine.verify_review(result['review']))
        self.assertEqual(result['runtime']['implementation'], 'openjiuwen.agent_teams.workflow.engine')
        self.assertEqual(result['runtime']['model_calls'], 0)
        kinds = [e['kind'] for e in result['events']]
        self.assertIn('workflow_started', kinds)
        self.assertIn('human_prompt', kinds)
        self.assertEqual(kinds[-1], 'workflow_paused')
        native_nodes = [e for e in result['events'] if e['kind'] == 'agent_started']
        self.assertTrue(native_nodes)
        self.assertTrue(all(e['node_type'] == 'human' for e in native_nodes))
        tool_logs = [e for e in result['events'] if e['kind'] == 'log' and 'tool_completed' in (e.get('message') or '')]
        self.assertEqual(len(tool_logs), len(engine.ROLE_NAMES))
        self.assertTrue((self.root / result['run_id'] / 'journal.json.wal').is_file())

    def test_restart_resume_keeps_author_note_without_closing_issues(self):
        first = self.runner.start(self.doc)
        restarted = WorkSwarmRunner(store_dir=self.root)
        result = restarted.resume(first['run_id'], first['pending']['correlation_id'], '解释已收到，暂未提供新的实验材料。')
        self.assertEqual(result['status'], 'completed')
        self.assertTrue(engine.verify_review(result['review']))
        self.assertFalse(result['review']['rebuttal']['changed'])
        self.assertEqual(result['review']['rebuttal']['closed_ids'], [])
        self.assertIn('human_replied', [e['kind'] for e in result['events']])
        self.assertEqual(result['events'][-1]['kind'], 'workflow_completed')
        self.assertEqual(result['review']['events'][0], first['review']['events'][0])
        self.assertTrue((self.root / first['run_id'] / 'journal.json').is_file())

    def test_revision_is_recomputed_and_only_matching_rule_closes(self):
        first = self.runner.start(self.doc)
        revised = copy.deepcopy(self.doc)
        revised['experiment']['reported_accuracy'] = 0.75
        result = self.runner.resume(first['run_id'], first['pending']['correlation_id'], '根据预测记录纠正报告准确率。', document=revised)
        self.assertEqual(result['status'], 'completed')
        self.assertEqual(result['review']['rebuttal']['closed_ids'], ['statistics.accuracy'])
        self.assertIn('data.leakage', [f['id'] for f in result['review']['findings'] if f['status'] == 'confirmed'])
        self.assertEqual(result['review']['input_hash'], engine.digest(revised))

    def test_wrong_correlation_rejected_without_consuming_pause(self):
        first = self.runner.start(self.doc)
        with self.assertRaisesRegex(ValueError, '轮次'):
            self.runner.resume(first['run_id'], 'other:round:0', '说明')
        self.assertEqual(self.runner.get(first['run_id'])['status'], 'awaiting_author')

    def test_duplicate_resume_rejected(self):
        first = self.runner.start(self.doc)
        self.runner.resume(first['run_id'], first['pending']['correlation_id'], '暂未修改。')
        with self.assertRaisesRegex(ValueError, '等待作者'):
            self.runner.resume(first['run_id'], first['pending']['correlation_id'], '重复回复。')

    def test_persisted_document_tampering_is_rejected(self):
        first = self.runner.start(self.doc)
        path = self.root / first['run_id'] / 'state.json'
        state = json.loads(path.read_text(encoding='utf-8'))
        state['document']['experiment']['reported_accuracy'] = 0.1
        path.write_text(json.dumps(state), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, '完整性'):
            self.runner.resume(first['run_id'], first['pending']['correlation_id'], '说明')

    def test_run_path_traversal_rejected(self):
        with self.assertRaises(ValueError):
            self.runner.get('../outside')

    def test_invalid_revision_does_not_consume_author_turn(self):
        first = self.runner.start(self.doc)
        with self.assertRaises(ValueError):
            self.runner.resume(first['run_id'], first['pending']['correlation_id'], '补充', document={})
        self.assertEqual(self.runner.get(first['run_id'])['status'], 'awaiting_author')

    def test_native_journal_tampering_is_rejected(self):
        first = self.runner.start(self.doc)
        journal = self.root / first['run_id'] / 'journal.json.wal'
        with journal.open('a', encoding='utf-8') as stream:
            stream.write('\n{}\n')
        with self.assertRaisesRegex(ValueError, '日志完整性'):
            self.runner.resume(first['run_id'], first['pending']['correlation_id'], '说明')


if __name__ == '__main__':
    unittest.main()
