# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Tests for V6 Frozen Benchmark Suite, Comparative Metrics, WAL Persistence & Workbench JS."""
from __future__ import annotations

import copy
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import tempfile
import unittest

from prototype.v6_benchmark_suite import (
    ALL_MODES,
    DIFF_SCHEMA,
    FROZEN_CASES_PATH,
    METRIC_DEFINITIONS,
    SCHEMA,
    BenchmarkHistoryStore,
    compare_benchmark_run_ids,
    compare_benchmark_runs,
    export_benchmark_markdown,
    list_frozen_case_summaries,
    load_frozen_cases,
    run_v6_benchmark,
)

DEMO_ROOT = Path(__file__).resolve().parents[2]
WORKBENCH_JS = DEMO_ROOT / 'prototype' / 'web' / 'v6_benchmark_workbench.js'

EXPECTED_CASE_IDS = tuple(f'BENCH-{i:02d}' for i in range(1, 16))
VALID_DIFFICULTIES = frozenset({'easy', 'medium', 'hard'})
VALID_VERDICTS = frozenset({
    'issue_detected',
    'qualifier_false_positive_guarded',
    'insufficient_evidence_flagged',
    'invalidation_detected',
    'graceful_error_handled',
})
BOUNDED_RATE_METRICS = (
    'precision',
    'recall',
    'f1',
    'evidence_grounding_rate',
    'citation_accuracy',
    'false_positive_rate',
    'false_negative_rate',
    'hallucination_rate',
    'human_agreement',
    'task_completion_rate',
    'recovery_success_rate',
)


class V6BenchmarkSuiteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.catalog = load_frozen_cases(FROZEN_CASES_PATH)
        cls.full_run = run_v6_benchmark(save=False, repeats=2)

    def test_frozen_cases_catalog_completeness_and_metadata(self) -> None:
        self.assertEqual(self.catalog.get('dataset_version'), 'lunheng.frozen-bench.v6.0')
        self.assertIn('Apache-2.0', str(self.catalog.get('license', '')))
        cases = self.catalog['cases']
        self.assertEqual(len(cases), 15)
        self.assertEqual(tuple(c['case_id'] for c in cases), EXPECTED_CASE_IDS)

        categories = set()
        for case in cases:
            for field in (
                'case_id',
                'category',
                'title',
                'source',
                'license',
                'difficulty',
                'task_description',
                'human_annotation',
                'expected_evidence_locators',
                'expected_verdict',
                'grading_rubric',
            ):
                self.assertIn(field, case, f'{case.get("case_id")} 缺少字段 {field}')
            self.assertIn(case['difficulty'], VALID_DIFFICULTIES)
            self.assertIn(case['expected_verdict'], VALID_VERDICTS)
            self.assertTrue(case['license'].strip())
            self.assertTrue(case['source'].strip())
            self.assertIsInstance(case['expected_evidence_locators'], list)
            self.assertGreaterEqual(len(case['expected_evidence_locators']), 1)
            self.assertIsInstance(case['grading_rubric'], dict)
            categories.add(case['category'])

            if 'fixture_path' in case:
                fp = (DEMO_ROOT / case['fixture_path']).resolve()
                self.assertTrue(fp.is_file(), f'实稿夹具不存在：{fp}')
            else:
                self.assertIsInstance(case.get('document'), dict)

        # All 15 cases represent distinct scientific failure modes
        self.assertEqual(len(categories), 15)

        # Verify summary listing helper
        summary = list_frozen_case_summaries()
        self.assertEqual(summary['case_count'], 15)
        self.assertEqual(len(summary['modes']), 4)

    def test_real_four_mode_benchmark_metrics_and_formulas(self) -> None:
        run = self.full_run
        self.assertTrue(run['ok'])
        self.assertEqual(run['schema'], SCHEMA)
        self.assertEqual(run['case_count'], 15)
        self.assertEqual(run['repeats'], 2)
        self.assertEqual(tuple(run['modes_evaluated']), ALL_MODES)

        for key in METRIC_DEFINITIONS:
            self.assertIn(key, run['metric_definitions'])

        for mode in ALL_MODES:
            m = run['mode_metrics'][mode]
            self.assertEqual(m['total_cases'], 15)
            self.assertEqual(m['passed_cases'] + m['failed_cases'], 15)

            for rate_key in BOUNDED_RATE_METRICS:
                val = m[rate_key]
                self.assertIsInstance(val, (int, float), f'{mode}.{rate_key} 不是数值')
                self.assertGreaterEqual(val, 0.0, f'{mode}.{rate_key} < 0')
                self.assertLessEqual(val, 1.0, f'{mode}.{rate_key} > 1')

            cm = m['confusion_matrix']
            tp, fp, tn, fn = cm['tp'], cm['fp'], cm['tn'], cm['fn']
            exp_p = (tp / (tp + fp)) if (tp + fp) > 0 else 0.0
            exp_r = (tp / (tp + fn)) if (tp + fn) > 0 else 0.0
            exp_f1 = (2.0 * exp_p * exp_r / (exp_p + exp_r)) if (exp_p + exp_r) > 0 else 0.0
            exp_fpr = (fp / (fp + tn)) if (fp + tn) > 0 else 0.0
            exp_fnr = (fn / (tp + fn)) if (tp + fn) > 0 else 0.0

            self.assertAlmostEqual(m['precision'], exp_p, places=3)
            self.assertAlmostEqual(m['recall'], exp_r, places=3)
            self.assertAlmostEqual(m['f1'], exp_f1, places=3)
            self.assertAlmostEqual(m['false_positive_rate'], exp_fpr, places=3)
            self.assertAlmostEqual(m['false_negative_rate'], exp_fnr, places=3)
            self.assertAlmostEqual(m['recall'] + m['false_negative_rate'], 1.0, places=3)
            self.assertAlmostEqual(m['citation_accuracy'] + m['hallucination_rate'], 1.0, places=3)

            # Offline honesty: strictly 0 model calls and $0.0000 cost
            self.assertEqual(m['model_call_count'], 0)
            self.assertEqual(m['cost_per_task_usd'], 0.0)
            self.assertGreaterEqual(m['avg_latency_ms'], 0.0)
            self.assertGreaterEqual(m['p95_latency_ms'], m['avg_latency_ms'] * 0.5)
            self.assertIsNotNone(m['bootstrap_ci95_ms'])
            self.assertEqual(len(m['bootstrap_ci95_ms']), 2)
            # Clean completion across all 15 cases including malformed BENCH-15
            self.assertEqual(m['task_completion_rate'], 1.0)

    def test_v6_evidence_intel_improvements_and_planner_recovery(self) -> None:
        run = self.full_run
        drill = {item['case_id']: item for item in run['case_drilldown']}

        pure = run['mode_metrics']['pure_rules_v5']
        v6 = run['mode_metrics']['v6_evidence_intel']
        planner = run['mode_metrics']['v6_agent_planner']

        # V6 Evidence Intel genuinely outperforms pure_rules_v5 on F1, recall, FPR, and hallucination
        self.assertGreater(v6['f1'], pure['f1'])
        self.assertGreater(v6['recall'], pure['recall'])
        self.assertLess(v6['false_positive_rate'], pure['false_positive_rate'])
        self.assertEqual(v6['hallucination_rate'], 0.0)
        self.assertGreater(pure['hallucination_rate'], 0.0)

        # Explicit case-level improvements over pure_rules_v5:
        # cross-ref (BENCH-04), verbatim rail (BENCH-06), CASIMIR qualifier guard (BENCH-08),
        # cross-version invalidation (BENCH-12), rebuttal mismatch (BENCH-13)
        for cid in ('BENCH-04', 'BENCH-06', 'BENCH-08', 'BENCH-12', 'BENCH-13'):
            self.assertFalse(drill[cid]['modes']['pure_rules_v5']['passed'], f'{cid} 应暴露纯规则基线短板')
            self.assertTrue(drill[cid]['modes']['v6_evidence_intel']['passed'], f'{cid} V6 证据智能应通过')

        # V6 Agent Planner exercises real SQLite WAL pause -> resume recovery
        self.assertTrue(planner['recovery_supported'])
        self.assertGreaterEqual(planner['recovery_counts']['attempted'], 3)
        self.assertEqual(planner['recovery_success_rate'], 1.0)
        self.assertTrue(drill['BENCH-08']['modes']['v6_agent_planner']['passed'])

        # Honest comparison summary reports improvements, unchanged, AND remaining failures transparently
        comp = run['comparison_summary']
        self.assertGreaterEqual(comp['improvements_count'], 5)
        self.assertGreaterEqual(comp['unchanged_count'], 5)
        self.assertEqual(comp['regressions_count'], 0)
        self.assertGreater(len(comp['remaining_failures']), 0)
        self.assertGreaterEqual(len(comp['mode_recommendations']), 4)

    def test_sqlite_wal_history_store_compare_and_markdown_export(self) -> None:
        with tempfile.TemporaryDirectory(prefix='lh_v6_bm_test_') as td:
            db_path = Path(td) / 'v6_benchmarks.sqlite3'
            store = BenchmarkHistoryStore(db_path)

            # Verify WAL journal mode
            conn = sqlite3.connect(db_path)
            try:
                mode = conn.execute('PRAGMA journal_mode').fetchone()[0]
            finally:
                conn.close()
            self.assertEqual(str(mode).lower(), 'wal')

            # Save two real subset runs (fast) and verify persistence & listing
            run_a = run_v6_benchmark(
                modes=['pure_rules_v5', 'v6_evidence_intel'],
                case_ids=['BENCH-01', 'BENCH-04', 'BENCH-08', 'BENCH-15'],
                repeats=1,
                store=store,
                save=True,
                label='Baseline-A',
            )
            run_b = run_v6_benchmark(
                modes=['pure_rules_v5', 'v6_evidence_intel'],
                case_ids=['BENCH-01', 'BENCH-04', 'BENCH-08', 'BENCH-15'],
                repeats=1,
                store=store,
                save=True,
                label='Candidate-B',
            )
            self.assertTrue(run_a['saved'])
            self.assertTrue(run_b['saved'])

            history = store.list_runs(limit=10)
            self.assertEqual(len(history), 2)
            loaded_a = store.get_run(run_a['run_id'])
            self.assertIsNotNone(loaded_a)
            self.assertEqual(loaded_a['run_id'], run_a['run_id'])

            # Identical runs show 0 regressions
            diff_same = compare_benchmark_run_ids(store, run_a['run_id'], run_b['run_id'])
            self.assertEqual(diff_same['schema'], DIFF_SCHEMA)
            self.assertFalse(diff_same['regression_detected'])
            self.assertEqual(diff_same['case_flips'], [])

            # Synthetic degraded candidate MUST trigger regression_detected=True
            degraded = copy.deepcopy(run_b)
            degraded['run_id'] = 'v6bm_degraded_probe'
            degraded['mode_metrics']['v6_evidence_intel']['f1'] = 0.5
            degraded['per_mode_cases']['v6_evidence_intel'][1]['passed'] = False
            degraded['per_mode_cases']['v6_evidence_intel'][1]['actual_verdict'] = 'no_issue_detected'
            diff_reg = compare_benchmark_runs(run_a, degraded)
            self.assertTrue(diff_reg['regression_detected'])
            self.assertEqual(len(diff_reg['case_flips']), 1)
            self.assertEqual(diff_reg['case_flips'][0]['flip'], 'regressed')

            # Markdown export covers all modes, formulas, 15 cases, and epistemic disclaimer
            md = export_benchmark_markdown(self.full_run)
            for m in ALL_MODES:
                self.assertIn(m, md)
            for cid in EXPECTED_CASE_IDS:
                self.assertIn(cid, md)
            self.assertIn('TP / (TP + FP)', md)
            self.assertIn('认知诚实声明', md)

    def test_workbench_js_syntax_and_design_invariants(self) -> None:
        self.assertTrue(WORKBENCH_JS.is_file(), f'缺少前端文件：{WORKBENCH_JS}')
        node = shutil.which('node')
        if node:
            proc = subprocess.run(
                [node, '--check', str(WORKBENCH_JS)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, f'node --check 失败：{proc.stderr}')

        src = WORKBENCH_JS.read_text(encoding='utf-8')
        self.assertIn('window.lunhengV6Benchmark', src)
        self.assertIn('/api/v6/benchmark/run', src)
        self.assertIn('/api/v6/benchmark/compare', src)
        self.assertIn('v6-benchmark-workbench', src)

        # Extract injected CSS block and enforce LunHeng V5/V6 design-system invariants
        m = re.search(r'style\.textContent\s*=\s*`([\s\S]*?)`;', src)
        self.assertIsNotNone(m, '未找到注入样式块')
        css = m.group(1)
        self.assertNotRegex(css, r'border-left\b', '禁止使用 border-left')
        self.assertNotRegex(css, r'border-inline-start\b', '禁止使用 border-inline-start')
        self.assertNotRegex(css, r'font-weight\s*:\s*(?:6[1-9]\d|[7-9]\d\d)', '禁止 font-weight > 600')
        self.assertNotRegex(css, r'letter-spacing\s*:\s*-', '禁止负 letter-spacing')
        self.assertNotRegex(css, r'#[0-9a-fA-F]{3,8}\b', 'CSS 中禁止硬编码 hex 颜色，必须仅使用设计 token 变量')
        self.assertNotRegex(css, r'\brgba?\s*\(', 'CSS 中禁止硬编码 rgb/rgba 颜色，必须仅使用设计 token 变量')


if __name__ == '__main__':
    unittest.main()
