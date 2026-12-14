# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Unit tests for V5 Autonomous Research Task Planner, WAL Executor & Command Router."""
from __future__ import annotations

from contextlib import closing
import copy
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest import mock

from prototype.engine import sample_input
from prototype.ingest import ingest_document
from prototype.task_planner import (
    ResearchTaskStore,
    cancel_research_task,
    execute_research_task,
    plan_research_task,
    resume_research_task,
    route_natural_command,
)

DEMO_ROOT = Path(__file__).resolve().parents[2]
REAL_SOURCES = DEMO_ROOT / 'prototype' / 'data' / 'real_sources'
QASPER_MUTATED_ZIP = REAL_SOURCES / 'dev' / '2105-03011' / 'mutated.zip'
CASIMIR_ORIGINAL_ZIP = REAL_SOURCES / 'holdout' / '2403-00241' / 'original.zip'


def _load_zip_document(path: Path) -> dict:
    return ingest_document(path.name, path.read_bytes())['document']


class TaskPlannerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.qasper_doc = _load_zip_document(QASPER_MUTATED_ZIP)
        cls.casimir_doc = _load_zip_document(CASIMIR_ORIGINAL_ZIP)
        cls.sample_doc = sample_input()

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / 'agent_tasks.sqlite3'
        self.store = ResearchTaskStore(self.db_path)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _assert_valid_dag(self, plan: dict) -> None:
        steps = plan['steps']
        self.assertGreaterEqual(len(steps), 2)
        seen_ids: set[str] = set()
        for step in steps:
            for key in ('step_id', 'tool_name', 'title', 'reason', 'depends_on', 'status', 'track'):
                self.assertIn(key, step)
            self.assertIn(step['track'], ('A_deterministic', 'B_agent'))
            for dep in step['depends_on']:
                self.assertIn(dep, seen_ids, f'依赖 {dep} 必须位于拓扑前序步骤')
            seen_ids.add(step['step_id'])

    def test_dynamic_dag_differentiation_across_three_distinct_goals(self) -> None:
        plan_stats = plan_research_task('统计与样本量专项核查', self.casimir_doc, allow_model=False)
        plan_submit = plan_research_task('投稿前全维度自查与回复信准备', self.qasper_doc, allow_model=False)
        plan_deep = plan_research_task('文献与反证深度核查', self.casimir_doc, allow_model=False)

        for p in (plan_stats, plan_submit, plan_deep):
            self._assert_valid_dag(p)
            self.assertFalse(p['allow_model'])

        tools_stats = [s['tool_name'] for s in plan_stats['steps']]
        tools_submit = [s['tool_name'] for s in plan_submit['steps']]
        tools_deep = [s['tool_name'] for s in plan_deep['steps']]

        # Exact tailored DAG verification
        self.assertEqual(
            tools_stats,
            ['deterministic_audit', 'computed_facts', 'qualifier_disambiguation'],
        )
        self.assertIn('deterministic_audit', tools_submit)
        self.assertIn('submission_readiness', tools_submit)
        self.assertIn('citation_metadata_audit', tools_submit)
        self.assertIn('rebuttal_preview', tools_submit)
        self.assertNotIn('computed_facts', tools_submit)

        self.assertIn('deterministic_audit', tools_deep)
        self.assertIn('citation_metadata_audit', tools_deep)
        self.assertIn('react_deep_investigation', tools_deep)

        # All 3 goals produce strictly distinct tool sequences
        self.assertEqual(len({tuple(tools_stats), tuple(tools_submit), tuple(tools_deep)}), 3)

        # Track B step obeys allow_model=False consent flag
        b_step = next(s for s in plan_deep['steps'] if s['tool_name'] == 'react_deep_investigation')
        self.assertEqual(b_step['track'], 'B_agent')
        self.assertFalse(b_step['requires_model_consent'])

    def test_english_goals_also_differentiate(self) -> None:
        p1 = plan_research_task('Statistical accuracy and sample size qualifier audit', self.sample_doc)
        p2 = plan_research_task('Pre-submission readiness checklist and rebuttal letter draft', self.sample_doc)
        t1 = [s['tool_name'] for s in p1['steps']]
        t2 = [s['tool_name'] for s in p2['steps']]
        self.assertNotEqual(t1, t2)
        self.assertIn('computed_facts', t1)
        self.assertIn('qualifier_disambiguation', t1)
        self.assertIn('submission_readiness', t2)
        self.assertIn('rebuttal_preview', t2)

    def test_real_execution_on_qasper_mutated_zero_llm_calls(self) -> None:
        task = execute_research_task(
            self.store,
            '投稿前全维度自查与回复信准备',
            self.qasper_doc,
            allow_model=False,
        )
        self.assertEqual(task['status'], 'completed')
        self.assertFalse(task['allow_model'])
        self.assertIsNone(task['error'])
        self.assertGreaterEqual(task['elapsed_ms'], 0)

        by_tool = {s['tool_name']: s for s in task['results']['steps']}
        self.assertIn('deterministic_audit', by_tool)
        self.assertIn('submission_readiness', by_tool)
        self.assertIn('citation_metadata_audit', by_tool)
        self.assertIn('rebuttal_preview', by_tool)

        # Verify real AuditProbe conflict extracted from QASPER mutated.zip
        det = by_tool['deterministic_audit']
        self.assertEqual(det['status'], 'completed')
        self.assertIn('ledger.table_conflict.accuracy.test.auditprobe', det['details']['finding_ids'])
        self.assertGreaterEqual(det['details']['confirmed'], 1)
        self.assertTrue(len(det['anchors']) >= 1)

        # Verify rebuttal preview preserves epistemic honesty
        reb = by_tool['rebuttal_preview']
        self.assertEqual(reb['status'], 'completed')
        self.assertTrue(reb['details']['filename'].endswith('-zh.md'))
        self.assertIn('Pending Author Verification', reb['details']['preview_excerpt'])

        # Verify structured Markdown mission report
        report = task['mission_report']
        self.assertIn('# 论衡 LunHeng · 自主科研任务审计报告', report)
        self.assertIn('allow_model=False', report)
        self.assertIn('deterministic_audit', report)
        self.assertIn('rebuttal_preview', report)

    def test_real_execution_on_casimir_original_qualifier_and_citation_audit(self) -> None:
        task = execute_research_task(
            self.store,
            '统计与样本量专项核查',
            self.casimir_doc,
            allow_model=False,
        )
        self.assertEqual(task['status'], 'completed')
        by_tool = {s['tool_name']: s for s in task['results']['steps']}
        self.assertEqual(
            list(by_tool.keys()),
            ['deterministic_audit', 'computed_facts', 'qualifier_disambiguation'],
        )

        # Real CASIMIR count conflict + real paired qualifier disambiguation on PG1-P63
        det = by_tool['deterministic_audit']
        self.assertIn('ledger.count_conflict.sample.test', det['details']['finding_ids'])

        qual = by_tool['qualifier_disambiguation']
        self.assertEqual(qual['status'], 'completed')
        self.assertGreaterEqual(qual['details']['paired_hit_count'], 1)
        self.assertGreaterEqual(qual['details']['conflict_linked_hits'], 1)
        hit_pids = [h['paragraph_id'] for h in qual['details']['hits']]
        self.assertIn('PG1-P63', hit_pids)

        # Citation audit + Track B offline ReAct investigation on CASIMIR (0 LLM calls!)
        deep_task = execute_research_task(
            self.store,
            '文献与反证深度核查',
            self.casimir_doc,
            allow_model=False,
        )
        self.assertEqual(deep_task['status'], 'completed')
        deep_by_tool = {s['tool_name']: s for s in deep_task['results']['steps']}
        cit = deep_by_tool['citation_metadata_audit']
        self.assertEqual(cit['details']['external_network_calls'], 0)
        self.assertEqual(cit['details']['counts']['total'], 1)
        self.assertEqual(cit['details']['counts']['format_valid_offline'], 1)

        inv = deep_by_tool['react_deep_investigation']
        self.assertEqual(inv['status'], 'completed')
        self.assertEqual(inv['details']['mode'], 'local-deterministic-fallback')
        self.assertIsNone(inv['details']['model'])
        self.assertGreaterEqual(inv['details']['citations_verified'], 1)

    def test_citation_audit_blocks_ssrf_offline_and_sample_computed_facts(self) -> None:
        doc = copy.deepcopy(self.sample_doc)
        doc['references'].append({
            'id': 'R_SSRF',
            'doi': 'http://127.0.0.1:8080/internal-admin',
            'paragraph_id': 'P1',
            'title': 'Adversarial SSRF Test Reference',
        })
        task = execute_research_task(
            self.store,
            '统计复算与文献元数据核查',
            doc,
            allow_model=False,
        )
        self.assertEqual(task['status'], 'completed')
        by_tool = {s['tool_name']: s for s in task['results']['steps']}

        facts = by_tool['computed_facts']
        self.assertGreater(facts['details']['test_row_count'], 0)
        self.assertIsNotNone(facts['details']['exact_accuracy_fraction'])
        self.assertGreaterEqual(facts['findings_count'], 1)

        cit = by_tool['citation_metadata_audit']
        self.assertEqual(cit['details']['external_network_calls'], 0)
        self.assertGreaterEqual(cit['details']['counts']['anti_ssrf_blocked'], 1)

    def test_pause_sqlite_wal_reload_and_resume_zero_recomputation(self) -> None:
        # Confirm SQLite WAL mode is enabled on disk
        with closing(sqlite3.connect(self.db_path)) as conn:
            mode = conn.execute('PRAGMA journal_mode').fetchone()[0]
        self.assertEqual(str(mode).lower(), 'wal')

        paused = execute_research_task(
            self.store,
            '统计与样本量专项核查',
            self.casimir_doc,
            allow_model=False,
            pause_after_step=1,
        )
        task_id = paused['task_id']
        self.assertEqual(paused['status'], 'paused')
        self.assertEqual(paused['results']['paused_after_step_id'], 'step_1')
        self.assertEqual(paused['plan']['steps'][0]['status'], 'completed')
        self.assertEqual(paused['plan']['steps'][1]['status'], 'paused')
        self.assertEqual(paused['plan']['steps'][2]['status'], 'paused')
        self.assertEqual(len(paused['results']['steps']), 1)

        orig_step1 = paused['results']['steps'][0]
        self.assertEqual(orig_step1['execution_count'], 1)
        orig_executed_at = orig_step1['executed_at']
        orig_elapsed_ms = orig_step1['elapsed_ms']

        # Reload from SQLite WAL using a fresh ResearchTaskStore instance
        reloaded_store = ResearchTaskStore(self.db_path)
        loaded = reloaded_store.get_task(task_id)
        self.assertIsNotNone(loaded)
        self.assertEqual(loaded['status'], 'paused')

        # Guard prototype.engine.review to PROVE step_1 is NOT recomputed during resume
        with mock.patch(
            'prototype.engine.review',
            side_effect=AssertionError('deterministic_audit 不得在 WAL 断点恢复时被重复计算'),
        ):
            resumed = resume_research_task(reloaded_store, task_id, self.casimir_doc)

        self.assertEqual(resumed['status'], 'completed')
        self.assertEqual(resumed['results']['resume_count'], 1)
        self.assertEqual(resumed['results']['recomputed_completed_steps'], 0)
        self.assertEqual(resumed['results']['last_resumed_step_ids'], ['step_2', 'step_3'])

        steps_by_id = {s['step_id']: s for s in resumed['results']['steps']}
        self.assertEqual(steps_by_id['step_1']['execution_count'], 1)
        self.assertEqual(steps_by_id['step_1']['executed_at'], orig_executed_at)
        self.assertEqual(steps_by_id['step_1']['elapsed_ms'], orig_elapsed_ms)
        self.assertEqual(steps_by_id['step_2']['status'], 'completed')
        self.assertEqual(steps_by_id['step_3']['status'], 'completed')
        # Qualifier disambiguation still received the rehydrated review snapshot from WAL!
        self.assertGreaterEqual(steps_by_id['step_3']['details']['conflict_linked_hits'], 1)

    def test_failed_step_retry_on_resume_without_recomputing_done_steps(self) -> None:
        with mock.patch(
            'prototype.task_planner._exec_computed_facts',
            side_effect=RuntimeError('simulated transient failure'),
        ):
            failed = execute_research_task(
                self.store,
                '统计与样本量专项核查',
                self.sample_doc,
                allow_model=False,
            )

        self.assertEqual(failed['status'], 'failed')
        self.assertIn('simulated transient failure', failed['error'])
        by_id = {s['step_id']: s for s in failed['results']['steps']}
        self.assertEqual(by_id['step_1']['status'], 'completed')
        self.assertEqual(by_id['step_2']['status'], 'failed')
        self.assertEqual(by_id['step_3']['status'], 'skipped')

        # Resume with retry_failed=True; step_1 must NOT be recomputed
        with mock.patch(
            'prototype.engine.review',
            side_effect=AssertionError('已完成步骤 step_1 不应在失败重试时重算'),
        ):
            recovered = resume_research_task(self.store, failed['task_id'], self.sample_doc, retry_failed=True)

        self.assertEqual(recovered['status'], 'completed')
        rec_by_id = {s['step_id']: s for s in recovered['results']['steps']}
        self.assertEqual(rec_by_id['step_1']['execution_count'], 1)
        self.assertEqual(rec_by_id['step_2']['status'], 'completed')
        self.assertEqual(rec_by_id['step_2']['execution_count'], 2)
        self.assertEqual(rec_by_id['step_3']['status'], 'completed')

    def test_cancel_and_list_tasks_persistence(self) -> None:
        t1 = execute_research_task(
            self.store,
            '可断点暂停演示',
            self.qasper_doc,
            pause_after_step=1,
        )
        cancelled = cancel_research_task(self.store, t1['task_id'])
        self.assertEqual(cancelled['status'], 'cancelled')
        self.assertEqual(cancelled['plan']['steps'][0]['status'], 'completed')
        for rem in cancelled['plan']['steps'][1:]:
            self.assertEqual(rem['status'], 'cancelled')

        with self.assertRaises(ValueError):
            resume_research_task(self.store, t1['task_id'], self.qasper_doc)

        t2 = execute_research_task(
            self.store,
            '统计与样本量专项核查',
            self.sample_doc,
        )
        self.assertEqual(t2['status'], 'completed')
        with self.assertRaises(ValueError):
            cancel_research_task(self.store, t2['task_id'])

        reloaded = ResearchTaskStore(self.db_path)
        all_tasks = reloaded.list_tasks(limit=10)
        self.assertEqual(len(all_tasks), 2)
        self.assertEqual({t['task_id'] for t in all_tasks}, {t1['task_id'], t2['task_id']})
        cancelled_only = reloaded.list_tasks(status='cancelled')
        self.assertEqual(len(cancelled_only), 1)
        self.assertEqual(cancelled_only[0]['task_id'], t1['task_id'])

    def test_natural_language_command_router_intents_and_safety_flags(self) -> None:
        cases = [
            ('加载 QASPER', 'load_fixture', 'load_fixture', 'review', True, {'fixture_id': 'qasper_mutated'}),
            ('打开审稿回复信', 'open_rebuttal', 'open_rebuttal_studio', 'review', False, {'style': 'academic_zh'}),
            ('运行 A/B 回归门禁', 'run_evolution_ab_gate', 'run_evolution_ab_gate', 'settings', True, {'preset': 'safe_qualifier'}),
            ('对比 QASPER 版本', 'compare_versions', 'compare_versions', 'history', False, {'demo': 'qasper'}),
            ('沙盒试修', 'open_patch_sandbox', 'open_patch_studio', 'review', False, {}),
            ('规划统计与复现核查', 'plan_research_task', 'plan_and_execute_task', 'workflow', True, {'goal': '规划统计与复现核查'}),
            ('查看生态护栏沙盒', 'open_ecosystem_sandbox', 'open_ecosystem_sandbox', 'ecosystem', False, {'section': 'rail_sandbox'}),
        ]
        for query, exp_intent, exp_action, exp_tab, exp_confirm, exp_params in cases:
            with self.subTest(query=query):
                res = route_natural_command(query)
                self.assertTrue(res['matched'])
                self.assertEqual(res['intent'], exp_intent)
                self.assertEqual(res['action_type'], exp_action)
                self.assertEqual(res['target_tab'], exp_tab)
                self.assertEqual(res['requires_confirmation'], exp_confirm)
                for k, v in exp_params.items():
                    self.assertEqual(res['params'].get(k), v)
                self.assertTrue(res['label'])
                self.assertTrue(res['explanation'])

        # Unmatched & empty queries return clean safe non-match
        unmatched = route_natural_command('随机无关文本 xyz123')
        self.assertFalse(unmatched['matched'])
        self.assertFalse(unmatched['requires_confirmation'])
        self.assertIsNone(unmatched['action_type'])

        empty = route_natural_command('   ')
        self.assertFalse(empty['matched'])
        self.assertFalse(empty['requires_confirmation'])

    def test_validation_guards_and_delete_task(self) -> None:
        with self.assertRaises(ValueError):
            plan_research_task('', self.sample_doc)
        with self.assertRaises(ValueError):
            plan_research_task('统计核查', self.sample_doc, allow_model='false')  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            execute_research_task(self.store, '统计核查', self.sample_doc, pause_after_step=0)
        with self.assertRaises(ValueError):
            execute_research_task(self.store, '统计核查', self.sample_doc, pause_after_step=True)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            self.store.get_task('../bad')
        self.assertIsNone(self.store.get_task('task_nonexistent01'))

        t = execute_research_task(self.store, '统计与样本量专项核查', self.sample_doc)
        self.assertTrue(self.store.delete_task(t['task_id']))
        self.assertIsNone(self.store.get_task(t['task_id']))


if __name__ == '__main__':
    unittest.main()
