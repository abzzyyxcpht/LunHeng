"""Unit tests for LunHeng Benchmark & Replay Telemetry Aggregator (`prototype.benchmark_panel`)."""
from __future__ import annotations

import json
from pathlib import Path
import re
import shutil
import tempfile
import unittest

import prototype  # noqa: F401
from prototype.benchmark_panel import DEMO_ROOT, build_benchmark_telemetry


class BenchmarkPanelTests(unittest.TestCase):
    def _read_json(self, rel_path: str) -> dict:
        return json.loads((DEMO_ROOT / rel_path).read_text(encoding='utf-8'))

    def test_real_evidence_metrics_match_disk_json_exactly(self):
        data = build_benchmark_telemetry()
        self.assertEqual(data['schema'], 'lunheng.benchmark-telemetry.v1')
        self.assertTrue(data['complete'])
        self.assertEqual(
            data['evidence_status'],
            {'dev_v2': True, 'holdout_v1': True, 'live_deepseek_e2e': True, 'soak_30min': True},
        )

        # 1. Open Corpus: Dev v2 & Holdout v1 strictly separated and exact
        dev_disk = self._read_json('evidence/real_sources/dev_v2_final.json')
        ho_disk = self._read_json('evidence/real_sources/holdout_final.json')

        corpus = data['open_corpus']
        self.assertTrue(corpus['available'])
        self.assertTrue(corpus['cohorts_separated'])
        self.assertEqual(corpus['total_papers'], dev_disk['metrics']['papers'] + ho_disk['metrics']['papers'])

        dev = corpus['dev_v2']
        self.assertTrue(dev['available'])
        self.assertEqual(dev['papers'], dev_disk['metrics']['papers'])
        self.assertEqual(dev['target_detection_rate'], dev_disk['metrics']['target_detection_rate'])
        self.assertEqual(dev['localization_hit_rate'], dev_disk['metrics']['localization_hit_rate'])
        self.assertEqual(dev['correct_close_rate'], dev_disk['metrics']['correct_close_rate'])
        self.assertEqual(dev['determinism_rate'], dev_disk['metrics']['determinism_rate'])
        self.assertEqual(dev['unmodified_confirmed_findings'], dev_disk['metrics']['unmodified_confirmed_findings'])
        self.assertEqual(dev['provider_calls'], dev_disk['metrics']['provider_calls'])
        self.assertAlmostEqual(dev['cell_coverage'], dev_disk['metrics']['cell_source_coverage_rate'], places=12)
        self.assertAlmostEqual(dev['wallclock_ms_per_paper'], dev_disk['metrics']['wallclock_ms_per_paper'], places=9)
        self.assertEqual(dev['cells_bound'], sum(c['cells_bound'] for c in dev_disk['cases']))
        self.assertEqual(dev['cells_total'], sum(c['cells_total'] for c in dev_disk['cases']))
        self.assertEqual(len(dev['cases']), 4)

        ho = corpus['holdout_v1']
        self.assertTrue(ho['available'])
        self.assertEqual(ho['papers'], ho_disk['metrics']['papers'])
        self.assertEqual(ho['target_detection_rate'], ho_disk['metrics']['target_detection_rate'])
        self.assertEqual(ho['unmodified_confirmed_findings'], ho_disk['metrics']['unmodified_confirmed_findings'])
        self.assertEqual(ho['provider_calls'], ho_disk['metrics']['provider_calls'])
        self.assertFalse(ho['tuning_on_frozen_set'])
        self.assertEqual(len(ho['cases']), 4)
        qb = ho['qualifier_boundary']
        self.assertIsNotNone(qb)
        self.assertEqual(qb['paper_id'], '2403-00241')
        self.assertEqual(qb['finding_id'], 'ledger.count_conflict.sample.test')
        self.assertEqual(qb['paragraph_id'], 'PG1-P63')
        self.assertIn('large test', qb['context_quote'])
        self.assertIn('small test', qb['context_quote'])
        self.assertFalse(qb['scientific_defect_confirmed'])

        # 2. Live Replay: exact values from live_deepseek_e2e.json
        live_disk = self._read_json('evidence/subproject_a/live_deepseek_e2e.json')
        replay = data['live_replay']
        self.assertTrue(replay['available'])
        self.assertEqual(replay['model'], live_disk['model'])
        self.assertEqual(replay['probe_ms'], live_disk['connectivity']['elapsed_ms'])
        self.assertEqual(replay['tool_calls'], live_disk['investigator']['rail_audit']['tool_calls'])
        self.assertEqual(replay['unique_tools'], len(set(live_disk['investigator']['trace_tools'])))
        self.assertEqual(replay['citations_verified'], live_disk['investigator']['citations_verified'])
        self.assertEqual(replay['citations_rejected'], live_disk['investigator']['citations_rejected'])
        self.assertEqual(replay['patches_verified'], live_disk['investigator']['patches_verified'])
        self.assertEqual(replay['swarm_candidates'], live_disk['agentic_swarm']['gate_stats']['total'])
        self.assertEqual(replay['swarm_tokens_used'], live_disk['agentic_swarm']['budget']['spent'])
        self.assertEqual(replay['swarm_budget'], live_disk['agentic_swarm']['budget']['total'])
        self.assertEqual(replay['swarm_started_status'], live_disk['agentic_swarm']['started_status'])
        self.assertEqual(replay['swarm_resumed_status'], live_disk['agentic_swarm']['resumed_status'])
        self.assertEqual(len(replay['swarm_blind_roles']), 4)

        # 3. 30-Min Soak Stability: exact values from soak-30min-final.json
        soak_disk = self._read_json('evidence/click-stability/after/soak-30min-final.json')
        soak = data['soak_stability']
        self.assertTrue(soak['available'])
        self.assertAlmostEqual(soak['elapsed_seconds'], soak_disk['elapsed_seconds'], places=6)
        self.assertEqual(soak['cycles'], soak_disk['cycles'])
        self.assertEqual(soak['errors_count'], len(soak_disk['errors']))
        self.assertEqual(soak['judges_count'], len(soak_disk['judges']))
        self.assertEqual(soak['provider_calls'], soak_disk['provider_calls'])
        self.assertTrue(soak['passed'])
        self.assertTrue(soak['meets_competition_30_minutes'])

    def test_live_replay_trace_steps_match_recorded_tools_in_order(self):
        live_disk = self._read_json('evidence/subproject_a/live_deepseek_e2e.json')
        data = build_benchmark_telemetry()
        steps = data['live_replay']['trace_steps']

        self.assertGreaterEqual(len(steps), 10)
        for idx, step in enumerate(steps, start=1):
            self.assertEqual(step['step'], idx)
            for key in ('id', 'stage', 'kind', 'title', 'tool', 'component', 'status', 'summary', 'source_pointer'):
                self.assertIn(key, step)
                self.assertTrue(str(step[key]).strip(), f'Empty {key} in step {idx}')

        recorded_tools = [s['tool'] for s in steps if s['kind'] == 'tool_call']
        self.assertEqual(recorded_tools, live_disk['investigator']['trace_tools'])

    def test_before_after_matrix_and_honesty_boundaries(self):
        data = build_benchmark_telemetry()
        matrix = data['before_after_matrix']
        self.assertEqual(len(matrix), 4)
        for row in matrix:
            self.assertTrue(row['id'])
            self.assertTrue(row['dimension'])
            self.assertTrue(row['baseline'])
            self.assertTrue(row['with_openjiuwen'])
            self.assertGreaterEqual(len(row['evidence_sources']), 1)

        boundaries = data['honesty_boundaries']
        self.assertGreaterEqual(len(boundaries), 4)
        joined = '\n'.join(boundaries)
        self.assertIn('开发组 v2', joined)
        self.assertIn('冻结组 v1', joined)
        self.assertIn('不外推', joined)
        self.assertIn('CASIMIR', joined)

    def test_zero_secrets_in_serialized_output(self):
        data = build_benchmark_telemetry()
        blob = json.dumps(data, ensure_ascii=False)
        for pattern in (
            r'sk-[A-Za-z0-9_\-]{12,}',
            r'Bearer\s+[A-Za-z0-9._\-]{12,}',
            r'api[_-]?key["\']?\s*[:=]\s*["\']?[A-Za-z0-9_\-]{8,}',
            r'-----BEGIN [A-Z ]*PRIVATE KEY-----',
        ):
            self.assertIsNone(re.search(pattern, blob, re.IGNORECASE), f'Secret-like pattern matched: {pattern}')

    def test_graceful_handling_of_missing_dir_partial_and_corrupt_files(self):
        with tempfile.TemporaryDirectory(prefix='lunheng-bm-missing-') as tmp:
            empty_root = Path(tmp)
            res = build_benchmark_telemetry(empty_root)
            self.assertFalse(res['complete'])
            self.assertFalse(res['open_corpus']['available'])
            self.assertFalse(res['open_corpus']['dev_v2']['available'])
            self.assertFalse(res['open_corpus']['holdout_v1']['available'])
            self.assertFalse(res['live_replay']['available'])
            self.assertEqual(res['live_replay']['trace_steps'], [])
            self.assertFalse(res['soak_stability']['available'])
            self.assertEqual(len(res['before_after_matrix']), 4)
            self.assertGreaterEqual(len(res['honesty_boundaries']), 4)

            # Corrupt JSON should never crash
            corrupt_path = empty_root / 'evidence' / 'real_sources' / 'dev_v2_final.json'
            corrupt_path.parent.mkdir(parents=True, exist_ok=True)
            corrupt_path.write_text('{not valid json!!!', encoding='utf-8')

            # Partial valid file (only live_deepseek_e2e.json present)
            live_dest = empty_root / 'evidence' / 'subproject_a' / 'live_deepseek_e2e.json'
            live_dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(DEMO_ROOT / 'evidence' / 'subproject_a' / 'live_deepseek_e2e.json', live_dest)

            partial = build_benchmark_telemetry(empty_root)
            self.assertFalse(partial['complete'])
            self.assertFalse(partial['open_corpus']['dev_v2']['available'])
            self.assertTrue(partial['live_replay']['available'])
            self.assertEqual(partial['live_replay']['model'], 'deepseek-v4.1-flash')
            self.assertGreaterEqual(len(partial['live_replay']['trace_steps']), 10)

    def test_accepts_repo_root_dir_transparently(self):
        repo_root = DEMO_ROOT.parent
        res = build_benchmark_telemetry(repo_root)
        self.assertTrue(res['complete'])
        self.assertEqual(res['open_corpus']['total_papers'], 8)


if __name__ == '__main__':
    unittest.main()
