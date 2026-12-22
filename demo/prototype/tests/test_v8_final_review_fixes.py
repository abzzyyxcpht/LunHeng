# Copyright (c) 2026 LunHeng Team. Apache-2.0.
"""独立代码审查发现的 Important 问题的回归测试。"""
from __future__ import annotations

import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request, urlopen
import threading

DEMO_ROOT = Path(__file__).resolve().parents[2]
if str(DEMO_ROOT) not in sys.path:
    sys.path.insert(0, str(DEMO_ROOT))


class StageWorkflowErrorPropagationTests(unittest.TestCase):
    def test_value_error_and_permission_error_survive_sdk_wrapper(self):
        from prototype.openjiuwen_stage_workflow import run_stage_workflow

        def raise_value():
            raise ValueError('自定义参数错误 xyz-123')

        with self.assertRaises(ValueError) as ctx:
            run_stage_workflow('err_prop_value', [('bad', raise_value)])
        self.assertIn('xyz-123', str(ctx.exception))

        def raise_perm():
            raise PermissionError('actor model denied')

        with self.assertRaises(PermissionError) as ctx2:
            run_stage_workflow('err_prop_perm', [('bad', raise_perm)])
        self.assertIn('actor model denied', str(ctx2.exception))

    def test_http_pipeline_internal_value_error_returns_400_not_500(self):
        from prototype.server import create_server

        with tempfile.TemporaryDirectory() as td:
            server = create_server(0, 'openjiuwen-workflow', db_path=Path(td) / 's.sqlite3')
            t = threading.Thread(target=server.serve_forever, daemon=True)
            t.start()
            try:
                body = {
                    'stage': 'analyze', 'project_id': 'ut_err_400', 'manuscript_key': 'bad_doc',
                    'document': {'manuscript': {'title': 'bad', 'paragraphs': []}, 'experiment': {}},
                }
                req = Request(
                    f'http://127.0.0.1:{server.server_port}/api/v8/workspace/pipeline',
                    data=json.dumps(body).encode('utf-8'),
                    headers={'Content-Type': 'application/json'}, method='POST',
                )
                from unittest.mock import patch
                code = None
                with patch('prototype.scientific_quality_v2.analyze_scientific_quality_v2',
                           side_effect=ValueError('节点内参数校验失败')):
                    try:
                        with urlopen(req, timeout=60) as resp:
                            code = resp.status
                    except __import__('urllib.error').error.HTTPError as e:
                        code = e.code
                        body_txt = e.read().decode('utf-8', errors='replace')
                        self.assertIn('error', body_txt)
                self.assertEqual(code, 400, f'expected HTTP 400 from inner ValueError, got {code}')
            finally:
                server.shutdown()
                server.server_close()


class LiveReadinessProbeTests(unittest.TestCase):
    def test_live_readiness_uses_current_masked_metadata_not_stale_snapshot(self):
        from prototype.v8_api_bridge import build_live_readiness_from_metadata

        r1 = build_live_readiness_from_metadata(
            {'provider': 'MiniMax', 'protocol': 'anthropic', 'model': 'm', 'configured': True, 'key_mask': 'DPAPI***'},
            {'DEEPSEEK_API_KEY': False, 'DASHSCOPE_API_KEY': False, 'MODELARTS_API_KEY': False, 'ANTHROPIC_API_KEY': False},
        )
        self.assertEqual(r1['online_comparative_eval_status'], 'Pending External API Credentials')
        self.assertEqual(r1['distinct_configured_providers_count'], 1)
        self.assertFalse(r1.get('live_network_calls_made', 0))

        r2 = build_live_readiness_from_metadata(
            {'provider': 'MiniMax', 'configured': False},
            {'DEEPSEEK_API_KEY': True, 'DASHSCOPE_API_KEY': True, 'MODELARTS_API_KEY': False, 'ANTHROPIC_API_KEY': False},
        )
        self.assertEqual(r2['distinct_configured_providers_count'], 2)
        self.assertTrue(r2.get('configured_unprobed'))


class PureStdioMcpHardeningTests(unittest.TestCase):
    def test_strict_arguments_parse_errors_bad_params_utf8_and_protocol_version(self):
        from prototype.engine import sample_input, audit_role

        with tempfile.TemporaryDirectory() as td:
            for mod, src in (
                ('fastmcp', "__getattr__ = lambda n: (_ for _ in ()).throw(ImportError('no server'))\nsettings = type('S', (), {'check_for_updates': 'off'})()\n"),
                ('mcp', "raise ImportError('no pywintypes')\n"),
            ):
                d = Path(td) / mod
                d.mkdir()
                (d / '__init__.py').write_text(src, encoding='utf-8')
            env = {k: v for k, v in os.environ.items() if k != 'PYTHONIOENCODING'}
            env['PYTHONPATH'] = str(td)
            env['PYTHONDONTWRITEBYTECODE'] = '1'

            doc = sample_input()
            msgs = [
                {'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {'protocolVersion': '2099-01-01'}},
                {'jsonrpc': '2.0', 'method': 'notifications/initialized', 'params': {}},
                {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/call', 'params': 'bad-params-string'},
                {'jsonrpc': '2.0', 'id': 3, 'method': 'tools/call', 'params': {'name': 'lunheng_check_statistics', 'arguments': {}}},
                {'jsonrpc': '2.0', 'id': 4, 'method': 'tools/call', 'params': {'name': 'lunheng_check_statistics', 'arguments': doc}},
                {'jsonrpc': '2.0', 'id': 5, 'method': 'tools/list', 'params': {}},
                {'jsonrpc': '2.0', 'id': 6, 'method': 'tools/call', 'params': {'name': 'lunheng_check_statistics', 'arguments': {'input': doc}}},
            ]
            raw_input = ('BAD_JSON_LINE\n' + '\n'.join(json.dumps(m, ensure_ascii=False) for m in msgs) + '\n').encode('utf-8')
            # 故意不用 -X utf8，并把 PYTHONIOENCODING 设为 gbk 验证二进制 UTF-8 输出不受 locale 影响
            env['PYTHONIOENCODING'] = 'gbk'
            proc = subprocess.run(
                [sys.executable, '-B', str(DEMO_ROOT / 'tools' / 'serve_mcp.py')],
                input=raw_input, cwd=str(DEMO_ROOT), env=env, capture_output=True, timeout=60,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr.decode('utf-8', errors='replace')[-1500:])
            text = proc.stdout.decode('utf-8')  # 非 UTF-8 输出会在这里直接失败
            replies = [json.loads(line) for line in text.splitlines() if line.strip()]
            by_id = {r.get('id'): r for r in replies if r.get('id') is not None}
            self.assertIn(1, by_id)
            self.assertNotEqual(by_id[1]['result']['protocolVersion'], '2099-01-01')
            self.assertIn(2, by_id)
            self.assertTrue(by_id[3]['result'].get('isError'))
            self.assertTrue(by_id[4]['result'].get('isError'))
            self.assertEqual(len(by_id[5]['result']['tools']), 6)
            for tool in by_id[5]['result']['tools']:
                self.assertIsNotNone(tool.get('outputSchema'))
            self.assertFalse(by_id[6]['result'].get('isError'))
            self.assertEqual(by_id[6]['result']['structuredContent'], audit_role('statistics', doc))


class EmbedUrlAndPycTests(unittest.TestCase):
    def test_desktop_embed_url_always_includes_explicit_review_tab(self):
        from prototype.desktop_web import DesktopStudio

        studio = DesktopStudio.__new__(DesktopStudio)
        studio.url = 'http://127.0.0.1:9999/'
        studio.app = SimpleNamespace(theme='light')
        url = studio._build_embed_url(session_id='abc123', tab='review')
        qs = parse_qs(urlsplit(url).query)
        self.assertEqual(qs.get('tab'), ['review'])

    def test_precompiled_pyc_uses_unchecked_hash_flag(self):
        from tools.build_v8_round4_windows_release import precompile_runtime_sdk

        with tempfile.TemporaryDirectory() as td:
            rt = Path(td) / 'runtime'
            pkg = rt / 'studio-sdk' / 'tiny_pkg'
            pkg.mkdir(parents=True)
            (pkg / '__init__.py').write_text('X = 1\n', encoding='utf-8')
            precompile_runtime_sdk(rt, python_executable=sys.executable, packages=('tiny_pkg',))
            pyc = next((pkg / '__pycache__').glob('*.pyc'))
            raw = pyc.read_bytes()
            flags = struct.unpack('<I', raw[4:8])[0]
            # PEP 552: bit0=hash-based, bit1=check_source；unchecked-hash 应满足 flags & 3 == 1
            self.assertEqual(flags & 3, 1, f'expected unchecked-hash pyc flags, got {flags & 3}')


if __name__ == '__main__':
    unittest.main()
