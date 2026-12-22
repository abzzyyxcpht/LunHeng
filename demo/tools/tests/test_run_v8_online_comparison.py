from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tools.run_v8_online_comparison import run_comparison, summarize_online_eval


def _online_entry(profile_id: str, provider: str, status: str = 'completed', exec_mode: str = 'live_online_llm'):
    return {
        'profile_id': profile_id, 'provider': provider, 'model': 'test-model',
        'architecture': 'single_agent', 'execution_mode': exec_mode, 'status': status,
        'task_completion_rate': 0.8, 'citation_accuracy': 0.9, 'hallucination_rate': 0.1,
        'f1': 0.85, 'precision': 0.86, 'recall': 0.84, 'p50_latency_ms': 1000, 'p95_latency_ms': 1800,
        'total_tokens': 1200, 'model_call_count': 10, 'estimated_cost_usd': 0.002,
    }


class OnlineComparisonRunnerTests(unittest.TestCase):
    def test_summarize_requires_two_distinct_completed_providers(self):
        res = {
            'eval_id': 'e1', 'offline_results': {'pure_rules_v5': {'f1': 0.5, 'precision': 0.8, 'recall': 0.3}},
            'online_results': {
                'deepseek_chat': _online_entry('deepseek_chat', 'DeepSeek'),
                'qwen_plus': _online_entry('qwen_plus', 'DashScope'),
            },
        }
        s = summarize_online_eval(res)
        self.assertTrue(s['completed_with_two_providers'])
        self.assertEqual(s['execution_source'], 'live_online_call')
        self.assertEqual(s['actual_tokens'], 2400)
        self.assertAlmostEqual(s['actual_cost_usd'], 0.004, places=6)
        self.assertEqual(s['citation_accuracy'], 0.9)
        self.assertIsNone(s['verbatim_quote_hit_rate'])

        res['online_results']['qwen_plus']['status'] = 'blocked_insufficient_balance'
        s2 = summarize_online_eval(res)
        self.assertFalse(s2['completed_with_two_providers'])

    def test_consent_and_provider_gates_prevent_runner_calls(self):
        calls = []
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(PermissionError):
                run_comparison(execute=True, consent=False, online_profiles=['deepseek_chat', 'qwen_plus'],
                               out_dir=Path(td), runner_fn=lambda **kw: calls.append(kw))
            self.assertEqual(calls, [])
            fake_profiles = [
                {'profile_id': 'deepseek_chat', 'provider': 'DeepSeek', 'configured': True},
                {'profile_id': 'qwen_plus', 'provider': 'DashScope', 'configured': False},
            ]
            with self.assertRaises(ValueError):
                run_comparison(execute=True, consent=True, online_profiles=['deepseek_chat', 'qwen_plus'],
                               out_dir=Path(td), runner_fn=lambda **kw: calls.append(kw), profiles=fake_profiles)
            self.assertEqual(calls, [])

    def test_successful_injected_run_writes_receipt_without_raw_keys(self):
        fake_profiles = [
            {'profile_id': 'deepseek_chat', 'provider': 'DeepSeek', 'configured': True},
            {'profile_id': 'qwen_plus', 'provider': 'DashScope', 'configured': True},
        ]
        fake_result = {
            'eval_id': 'e1', 'execution_mode': 'live_online_llm', 'offline_results': {},
            'online_results': {
                'deepseek_chat': _online_entry('deepseek_chat', 'DeepSeek'),
                'qwen_plus': _online_entry('qwen_plus', 'DashScope'),
            },
        }
        with tempfile.TemporaryDirectory() as td, patch.dict('os.environ', {'DEEPSEEK_API_KEY': 'sk-verysecret123456'}, clear=False):
            summary = run_comparison(
                execute=True, consent=True, online_profiles=['deepseek_chat', 'qwen_plus'], repeats=1,
                out_dir=Path(td), runner_fn=lambda **kw: fake_result, profiles=fake_profiles,
            )
            self.assertTrue(summary['completed_with_two_providers'])
            receipt = (Path(td) / 'online_model_eval_receipt.json').read_text(encoding='utf-8')
            self.assertNotIn('sk-verysecret123456', receipt)
            metrics = json.loads((Path(td) / 'v8_final_metrics_summary.json').read_text(encoding='utf-8'))
            self.assertTrue(metrics['online_model']['completed_with_two_providers'])


if __name__ == '__main__':
    unittest.main()
