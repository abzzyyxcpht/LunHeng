# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Tests for V8 final default openJiuwen orchestration and portable packaging fixes."""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

DEMO_ROOT = Path(__file__).resolve().parents[2]
if str(DEMO_ROOT) not in sys.path:
    sys.path.insert(0, str(DEMO_ROOT))

from prototype.tests.test_v8_round2_full_integration import SAMPLE_CLINICAL_DOC


class WorkflowStageRunnerTests(unittest.TestCase):
    def test_runner_executes_real_openjiuwen_components_in_order(self):
        from prototype.openjiuwen_stage_workflow import run_stage_workflow

        calls: list[str] = []

        def stage_a():
            calls.append('a')
            return {'value': 1}

        def stage_b():
            calls.append('b')
            return {'value': 2}

        def stage_c():
            calls.append('c')
            return {'value': 3}

        result = run_stage_workflow(
            'unit_test_pipeline',
            [('stage_a', stage_a), ('stage_b', stage_b), ('stage_c', stage_c)],
        )
        self.assertEqual(calls, ['a', 'b', 'c'])
        self.assertEqual(result['engine'], 'openjiuwen-workflow')
        self.assertEqual(result['node_count'], 3)
        self.assertEqual([n['node'] for n in result['node_trace']], ['stage_a', 'stage_b', 'stage_c'])
        self.assertTrue(result['session_id'])
        self.assertTrue(result['workflow_id'])
        self.assertFalse(result['llm_called'])
        self.assertEqual(result['model_calls'], 0)


class V8PipelineOrchestrationTests(unittest.TestCase):
    def test_analyze_and_recheck_return_openjiuwen_orchestration_trace(self):
        from prototype.v8_api_bridge import handle_v8_workspace_pipeline

        with tempfile.TemporaryDirectory() as td:
            res = handle_v8_workspace_pipeline(
                {
                    'stage': 'analyze',
                    'project_id': 'ut_v8_final_wf',
                    'manuscript_key': 'clinical_wf',
                    'document': copy.deepcopy(SAMPLE_CLINICAL_DOC),
                    'discipline': 'clinical',
                },
                storage_dir=Path(td),
            )
            self.assertGreater(len(res['tickets']), 0)
            self.assertTrue(res['ticket_audit_chain']['valid'])
            orch = res.get('orchestration') or {}
            self.assertEqual(orch.get('engine'), 'openjiuwen-workflow', orch)
            self.assertEqual(
                [n['node'] for n in orch.get('node_trace', [])],
                ['quality_v2', 'expert_collaboration', 'ticket_readiness'],
            )
            self.assertFalse(orch.get('llm_called', True))
            self.assertEqual(orch.get('model_calls'), 0)

            rev_doc = copy.deepcopy(SAMPLE_CLINICAL_DOC)
            rev_doc['manuscript']['paragraphs'][0]['text'] = rev_doc['manuscript']['paragraphs'][0]['text'].replace(
                'definitively proves that early therapy reduces 30-day mortality across all populations',
                'was associated with lower 30-day mortality in the observed sample',
            )
            rc = handle_v8_workspace_pipeline(
                {
                    'stage': 'revise_recheck',
                    'project_id': 'ut_v8_final_wf',
                    'manuscript_key': 'clinical_wf',
                    'original_document': copy.deepcopy(SAMPLE_CLINICAL_DOC),
                    'revised_document': rev_doc,
                    'previous_quality_report': res['quality_analysis'],
                    'author_response': '已将因果断言收窄为观察样本关联。',
                    'author_confirmed': True,
                },
                storage_dir=Path(td),
            )
            self.assertEqual(rc['stage'], 'revise_recheck')
            self.assertEqual((rc.get('orchestration') or {}).get('engine'), 'openjiuwen-workflow')
            self.assertTrue(rc['ticket_audit_chain']['valid'])


class DefaultEntrypointTests(unittest.TestCase):
    def test_server_cli_default_engine_is_openjiuwen_workflow(self):
        from prototype import server

        parser = server.build_arg_parser()
        self.assertEqual(parser.parse_args([]).engine, 'openjiuwen-workflow')
        self.assertEqual(parser.parse_args(['--engine', 'offline-rules']).engine, 'offline-rules')

    def test_desktop_and_quickstart_default_to_v8_and_openjiuwen(self):
        import quickstart
        from prototype import desktop_web

        self.assertEqual(desktop_web.STUDIO_SERVER_ENGINE, 'openjiuwen-workflow')
        self.assertEqual(desktop_web.STUDIO_TABS[0][0], 'workspace-v3')
        self.assertEqual(quickstart.choose_default_engine(True), 'openjiuwen-workflow')
        self.assertEqual(quickstart.choose_default_engine(False), 'offline-rules')


class WorkSwarmColdResilienceTests(unittest.TestCase):
    def test_swarm_worker_request_allows_cold_scan_window(self):
        from unittest.mock import patch
        from prototype import jiuwen_swarm
        import subprocess

        seen = {}

        def fake_run(cmd, **kwargs):
            seen['timeout'] = kwargs.get('timeout')
            return subprocess.CompletedProcess(cmd, 0, stdout='{"ok": true, "result": {"available": true}}', stderr='')

        with patch.object(jiuwen_swarm.subprocess, 'run', side_effect=fake_run):
            out = jiuwen_swarm._request({'operation': 'status'}, Path(tempfile.gettempdir()), sys.executable)
        self.assertTrue(out['available'])
        self.assertGreaterEqual(seen.get('timeout', 0), 150)


class PackagingAndColdPathTests(unittest.TestCase):
    def test_model_resilience_get_is_lightweight_and_bundled(self):
        code = (
            "import json, sys, time; "
            "from prototype.v8_api_bridge import handle_v8_model_resilience_get; "
            "t=time.perf_counter(); r=handle_v8_model_resilience_get(); "
            "print(json.dumps({'elapsed_s': round(time.perf_counter()-t, 3), "
            "'heavy_rail_loaded': 'prototype.jiuwen_rails' in sys.modules, "
            "'mr_module_loaded': 'prototype.model_resilience_v4' in sys.modules, "
            "'receipt_available': r.get('receipt_available'), "
            "'status': (r.get('live_readiness') or {}).get('online_comparative_eval_status')}))"
        )
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', PYTHONIOENCODING='utf-8')
        proc = subprocess.run(
            [sys.executable, '-B', '-X', 'utf8', '-c', code],
            cwd=DEMO_ROOT,
            env=env,
            capture_output=True,
            text=True,
            encoding='utf-8',
            timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr[-1500:])
        last = json.loads(proc.stdout.strip().splitlines()[-1])
        self.assertFalse(last['heavy_rail_loaded'])
        self.assertFalse(last['mr_module_loaded'])
        self.assertTrue(last['receipt_available'])
        self.assertLess(last['elapsed_s'], 1.5)
        self.assertEqual(last['status'], 'Pending External API Credentials')

    def test_mcp_cli_falls_back_when_fastmcp_server_support_missing(self):
        shim_src = (
            "class _Settings:\n"
            "    check_for_updates = 'off'\n"
            "settings = _Settings()\n"
            "__version__ = '3.4.9'\n"
            "def __getattr__(name):\n"
            "    raise ImportError('FastMCP server support is not installed. Install fastmcp-slim[server].')\n"
        )
        with tempfile.TemporaryDirectory() as td:
            pkg = Path(td) / 'fastmcp'
            pkg.mkdir()
            (pkg / '__init__.py').write_text(shim_src, encoding='utf-8')
            mpkg = Path(td) / 'mcp'
            mpkg.mkdir()
            (mpkg / '__init__.py').write_text("raise ImportError('Simulated mcp without pywintypes')\n", encoding='utf-8')
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', PYTHONIOENCODING='utf-8')
            env['PYTHONPATH'] = str(Path(td))
            proc = subprocess.run(
                [
                    sys.executable, '-B', '-X', 'utf8',
                    str(DEMO_ROOT / 'tools' / 'serve_mcp.py'), '--check', '--json',
                ],
                cwd=DEMO_ROOT,
                env=env,
                capture_output=True,
                text=True,
                encoding='utf-8',
                timeout=45,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr[-1500:])
            payload = json.loads(proc.stdout)
            self.assertEqual(payload['tool_count'], 6)

            from prototype.engine import sample_input, audit_role
            doc = sample_input()
            rpcs = [
                {'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {'protocolVersion': '2024-11-05'}},
                {'jsonrpc': '2.0', 'method': 'notifications/initialized', 'params': {}},
                {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list', 'params': {}},
                {'jsonrpc': '2.0', 'id': 3, 'method': 'tools/call',
                 'params': {'name': 'lunheng_check_statistics', 'arguments': {'input': doc}}},
            ]
            wire = subprocess.run(
                [sys.executable, '-B', '-X', 'utf8', str(DEMO_ROOT / 'tools' / 'serve_mcp.py')],
                input='\n'.join(json.dumps(x, ensure_ascii=False) for x in rpcs) + '\n',
                cwd=DEMO_ROOT, env=env, capture_output=True, text=True, encoding='utf-8', timeout=60,
            )
            self.assertEqual(wire.returncode, 0, wire.stderr[-1500:])
            replies = [json.loads(line) for line in wire.stdout.splitlines() if line.strip()]
            self.assertEqual([r.get('id') for r in replies], [1, 2, 3])
            self.assertEqual(len(replies[1]['result']['tools']), 6)
            call_res = replies[2]['result']
            self.assertFalse(call_res.get('isError'))
            self.assertEqual(call_res['structuredContent'], audit_role('statistics', doc))

    def test_expert_open_research_cache_stays_in_storage_dir(self):
        from prototype.engine import sample_input
        from prototype.v8_api_bridge import handle_v8_workspace_pipeline

        default_cache = DEMO_ROOT / '.local' / 'open_research_cache.sqlite3'
        before = (default_cache.stat().st_mtime_ns, default_cache.stat().st_size) if default_cache.is_file() else None
        with tempfile.TemporaryDirectory() as td:
            handle_v8_workspace_pipeline(
                {'stage': 'analyze', 'project_id': 'ut_cache_redirect', 'manuscript_key': 'cache_doc',
                 'document': sample_input(), 'discipline': 'engineering_cs'},
                storage_dir=Path(td),
            )
            self.assertTrue(list(Path(td).glob('**/open_research_cache.sqlite3')))
        after = (default_cache.stat().st_mtime_ns, default_cache.stat().st_size) if default_cache.is_file() else None
        self.assertEqual(after, before)

    def test_copy_v8_sources_includes_benchmark_assets_and_precompile_helper(self):
        from tools.build_v8_round4_windows_release import copy_v8_sources, precompile_runtime_sdk

        with tempfile.TemporaryDirectory() as td:
            app = Path(td) / 'app'
            app.mkdir()
            copy_v8_sources(app)
            base = app / 'source' / 'evidence' / 'benchmark'
            self.assertTrue((base / 'v8_round4_benchmark_v4_cases.json').is_file())
            self.assertTrue((base / 'v8_round4_benchmark_v4_receipt.json').is_file())
            self.assertTrue((base / 'v8_round4_model_eval_receipt.json').is_file())
            self.assertTrue((app / 'source' / 'tools' / 'serve_mcp.py').is_file())

            rt = Path(td) / 'runtime'
            mod = rt / 'studio-sdk' / 'tiny_pkg'
            mod.mkdir(parents=True)
            (mod / '__init__.py').write_text('VALUE = 42\n', encoding='utf-8')
            count = precompile_runtime_sdk(rt, python_executable=sys.executable, packages=('tiny_pkg',))
            self.assertGreaterEqual(count, 1)
            pycs = list((mod / '__pycache__').glob('*.pyc'))
            self.assertTrue(pycs)
            for pyc in pycs:
                raw = pyc.read_bytes()
                self.assertNotIn(str(td).encode('utf-8'), raw)



    def test_customize_nsis_script_replaces_round4_metadata(self):
        from tools.build_v8_round4_windows_release import customize_nsis_script

        raw = 'DisplayVersion "8.0.0-round4"\nDisplayName "论衡 LunHeng V8.0 (Round 4)"\nV8.0 Round 4 独立安装'
        out = customize_nsis_script(raw, '8.0.0', 'V8.0 正式竞赛版')
        self.assertIn('DisplayVersion "8.0.0"', out)
        self.assertIn('论衡 LunHeng V8.0"', out)
        self.assertNotIn('Round 4', out)
        self.assertNotIn('8.0.0-round4', out)


if __name__ == '__main__':
    unittest.main()
