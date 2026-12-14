# Copyright (c) 2026 LunHeng Team. Apache-2.0.
"""V5 end-to-end verification suite: CLI on real QASPER, lossless MCP parity, and 6/6 Hub clean-env receipt."""
from __future__ import annotations

import asyncio
import contextlib
import copy
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from prototype import cli, engine
from prototype.audit_io import import_audit
from prototype.computed_facts import compute_facts
from prototype.desktop_integrations import TOOLS as DESKTOP_MCP_TOOLS, run_client_session
from prototype.ingest import ingest_document
from prototype.json_values import transport_numbers

DEMO_ROOT = Path(__file__).resolve().parents[2]
QASPER_DIR = DEMO_ROOT / 'prototype' / 'data' / 'real_sources' / 'dev' / '2105-03011'
QASPER_MUTATED = QASPER_DIR / 'mutated.zip'
QASPER_REPAIRED = QASPER_DIR / 'repaired.zip'
AUDIT_RECEIPT_PATH = DEMO_ROOT / 'evidence' / 'ecosystem' / 'v5_clean_env_audit.json'
HUB_PACKAGES_DIR = DEMO_ROOT / 'evidence' / 'ecosystem' / 'hub_packages'
SERVE_MCP_SCRIPT = DEMO_ROOT / 'tools' / 'serve_mcp.py'
FASTMCP_AVAILABLE = importlib.util.find_spec('fastmcp') is not None

SHA256_RE = re.compile(r'^[0-9a-f]{64}$')
CREDENTIAL_ENV_MARKERS = ('API_KEY', 'API_TOKEN', 'ACCESS_TOKEN', 'SECRET', 'PASSWORD', 'AUTH_TOKEN')

EXPECTED_HUB_ASSETS = {
    'research-source-audit': ('Skill', 'research-source-audit.zip', '.venv'),
    'verbatim-evidence-rail-plugin': ('Plugin', 'verbatim-evidence-rail-plugin.zip', '.venv'),
    'evidence-gated-review-swarm': ('SwarmSkill', 'evidence-gated-review-swarm.zip', '.workswarm-venv'),
    'academic-citation-connector': ('Connector', 'academic-citation-connector.zip', '.venv'),
    'scientific-reproducibility-expert': ('Expert', 'scientific-reproducibility-expert.zip', '.venv'),
    'research-audit-expert-team': ('Expert Team', 'research-audit-expert-team.zip', '.venv'),
}


def _sanitized_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = {
        k: v
        for k, v in os.environ.items()
        if not any(marker in k.upper() for marker in CREDENTIAL_ENV_MARKERS)
    }
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    env['PYTHONIOENCODING'] = 'utf-8'
    env['FASTMCP_CHECK_FOR_UPDATES'] = 'off'
    env['FASTMCP_SHOW_CLI_BANNER'] = 'false'
    if extra:
        env.update(extra)
    return env


def _run_cli(argv: list[str]) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(argv)
    return code, out.getvalue(), err.getvalue()


def _direct_tool_call(role: str, document: dict) -> dict:
    if role == 'facts':
        return transport_numbers(compute_facts(copy.deepcopy(document)))
    return transport_numbers(engine.audit_role(role, copy.deepcopy(document)))


def _first_difference(expected, actual, path: str = '$') -> str | None:
    if type(expected) is not type(actual):
        return f'{path}: type {type(expected).__name__} != {type(actual).__name__}'
    if isinstance(expected, dict):
        if set(expected) != set(actual):
            return f'{path}: keys {sorted(expected)} != {sorted(actual)}'
        for key in expected:
            diff = _first_difference(expected[key], actual[key], f'{path}.{key}')
            if diff:
                return diff
        return None
    if isinstance(expected, list):
        if len(expected) != len(actual):
            return f'{path}: len {len(expected)} != {len(actual)}'
        for idx, (left, right) in enumerate(zip(expected, actual)):
            diff = _first_difference(left, right, f'{path}[{idx}]')
            if diff:
                return diff
        return None
    if expected != actual:
        return f'{path}: {expected!r} != {actual!r}'
    return None


class V5CliQasperEndToEndTests(unittest.TestCase):
    """CLI end-to-end check -> recheck -> verify -> report --html on real QASPER 2105.03011."""

    def setUp(self):
        self.assertTrue(QASPER_MUTATED.is_file(), f'Missing fixture: {QASPER_MUTATED}')
        self.assertTrue(QASPER_REPAIRED.is_file(), f'Missing fixture: {QASPER_REPAIRED}')
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory(prefix='lunheng-v5-cli-')))

    def test_qasper_check_recheck_verify_and_html_report_chain(self):
        first_audit = self.folder / 'qasper_first.json'
        second_audit = self.folder / 'qasper_second.json'
        html_report = self.folder / 'qasper_author_report.html'

        # 1. check on QASPER mutated.zip -> exit 1 + valid audit JSON with probe finding
        code, out, err = _run_cli([
            'check', str(QASPER_MUTATED),
            '--audit', str(first_audit),
            '--no-git',
        ])
        self.assertEqual(code, cli.EXIT_CONFIRMED, err)
        self.assertEqual(err, '')
        self.assertTrue(first_audit.is_file())
        self.assertIn('lh_audit_probe.tex:2', out)
        self.assertIn('lh_audit_probe.tex:10', out)
        self.assertIn('模型调用 0 次', out)

        first_pkg = json.loads(first_audit.read_text(encoding='utf-8'))
        self.assertEqual(first_pkg['format'], cli.FORMAT)
        self.assertEqual(len(first_pkg['reviews']), 1)
        first_review = first_pkg['reviews'][0]
        self.assertGreaterEqual(first_review['summary']['confirmed'], 1)
        self.assertRegex(first_review['integrity']['chain_head'], SHA256_RE)
        confirmed_ids = [f['id'] for f in first_review['findings'] if f['status'] == 'confirmed']
        self.assertIn('ledger.table_conflict.accuracy.test.auditprobe', confirmed_ids)

        # 2. recheck with QASPER repaired.zip -> exit 0 + probe finding closed
        code, out, err = _run_cli([
            'recheck', str(QASPER_REPAIRED),
            '--previous', str(first_audit),
            '--response', '统一摘要与实验表中的准确率数值。',
            '--audit', str(second_audit),
            '--no-git',
        ])
        self.assertEqual(code, cli.EXIT_CLEAN, err)
        self.assertEqual(err, '')
        self.assertTrue(second_audit.is_file())
        self.assertIn('本轮关闭 1 项', out)

        second_pkg = json.loads(second_audit.read_text(encoding='utf-8'))
        self.assertEqual(len(second_pkg['reviews']), 2)
        second_review = second_pkg['reviews'][-1]
        self.assertEqual(second_review['summary']['confirmed'], 0)
        self.assertIn('ledger.table_conflict.accuracy.test.auditprobe', second_review['rebuttal']['closed_ids'])
        self.assertRegex(second_review['integrity']['chain_head'], SHA256_RE)
        self.assertNotEqual(first_review['input_hash'], second_review['input_hash'])

        # 3. verify on second_audit -> exit 0; tampered audit -> exit 1
        code, out, err = _run_cli(['verify', str(second_audit)])
        self.assertEqual(code, cli.EXIT_CLEAN, err)
        self.assertIn('记录链校验通过', out)
        self.assertIn('2 个版本', out)

        tampered = copy.deepcopy(second_pkg)
        tampered['reviews'][-1]['summary']['decision'] = 'TAMPERED'
        tampered_path = self.folder / 'qasper_tampered.json'
        tampered_path.write_text(json.dumps(tampered, ensure_ascii=False), encoding='utf-8')
        t_code, t_out, _ = _run_cli(['verify', str(tampered_path)])
        self.assertEqual(t_code, cli.EXIT_CONFIRMED)
        self.assertIn('校验不通过', t_out)

        # 4. report --html -> exit 0 + valid standalone HTML with exact SHA-256 hashes
        code, out, err = _run_cli(['report', str(second_audit), '--html', str(html_report)])
        self.assertEqual(code, cli.EXIT_CLEAN, err)
        self.assertEqual(err, '')
        self.assertTrue(html_report.is_file())

        markup = html_report.read_text(encoding='utf-8')
        self.assertTrue(markup.startswith('<!doctype html><html lang="zh-CN">'))
        self.assertIn("Content-Security-Policy", markup)
        self.assertIn("default-src 'none'", markup)
        self.assertNotIn('<script', markup.lower())
        self.assertIn('统一摘要与实验表中的准确率数值。', markup)
        self.assertIn('lh_audit_probe.tex', markup)

        # Verify exact SHA-256 hashes (input_hash, facts_hash, session_hash) are embedded in HTML
        session = import_audit(second_pkg)
        facts = compute_facts(second_review['input_snapshot'])
        self.assertRegex(second_review['input_hash'], SHA256_RE)
        self.assertRegex(facts['facts_hash'], SHA256_RE)
        self.assertIn(f"材料哈希：{second_review['input_hash']}", markup)
        self.assertIn(f"计算事实哈希：{facts['facts_hash']}", markup)
        session_hash_match = re.search(r'会话哈希：([0-9a-f]{64})', markup)
        self.assertIsNotNone(session_hash_match, 'HTML report must contain 64-hex SHA-256 session_hash')
        self.assertEqual(len(session['history']), 2)

    def test_cli_subprocess_runs_offline_with_zero_api_keys(self):
        audit_path = self.folder / 'subproc_audit.json'
        proc = subprocess.run(
            [
                sys.executable, '-B', '-X', 'utf8', '-m', 'prototype.cli',
                'check', str(QASPER_MUTATED), '--audit', str(audit_path), '--no-git',
            ],
            cwd=str(DEMO_ROOT),
            env=_sanitized_env(),
            capture_output=True,
            text=True,
            encoding='utf-8',
            timeout=60,
        )
        self.assertEqual(proc.returncode, cli.EXIT_CONFIRMED, proc.stderr)
        self.assertTrue(audit_path.is_file())
        self.assertIn('模型调用 0 次', proc.stdout)


@unittest.skipUnless(FASTMCP_AVAILABLE, 'fastmcp is required for MCP parity tests')
class V5McpEngineParityTests(unittest.TestCase):
    """Lossless parity between direct prototype.engine/compute_facts and MCP TOOL_SPECS (zero net/keys)."""

    @classmethod
    def setUpClass(cls):
        from prototype import mcp_service
        cls.mcp_service = mcp_service
        cls.sample_doc = engine.sample_input()
        cls.qasper_doc = ingest_document(QASPER_MUTATED.name, QASPER_MUTATED.read_bytes())['document']

    def test_tool_specs_align_with_desktop_mcp_tools(self):
        fastmcp_names = [spec['name'] for spec in self.mcp_service.TOOL_SPECS]
        self.assertEqual(len(fastmcp_names), 6)
        self.assertEqual(set(fastmcp_names), set(DESKTOP_MCP_TOOLS))
        for spec in self.mcp_service.TOOL_SPECS:
            self.assertEqual(spec['role'], DESKTOP_MCP_TOOLS[spec['name']][0])

    def test_lossless_parity_all_six_tools_in_process_zero_network_zero_keys(self):
        server = self.mcp_service.build_server()
        tools = {tool.name: tool for tool in asyncio.run(server.list_tools())}
        self.assertEqual(set(tools), {spec['name'] for spec in self.mcp_service.TOOL_SPECS})

        # Ensure zero API keys and block any outbound socket connection during tool execution
        clean_env = _sanitized_env()
        with (
            mock.patch.dict(os.environ, clean_env, clear=True),
            mock.patch('socket.create_connection', side_effect=AssertionError('Outbound network call forbidden')),
        ):
            for doc_label, doc in (('sample_input', self.sample_doc), ('qasper_mutated', self.qasper_doc)):
                before_hash = engine.digest(doc)
                for spec in self.mcp_service.TOOL_SPECS:
                    name = spec['name']
                    role = spec['role']
                    with self.subTest(document=doc_label, tool=name):
                        direct = _direct_tool_call(role, doc)
                        mcp_res = asyncio.run(tools[name].run({'input': copy.deepcopy(doc)}))
                        self.assertFalse(mcp_res.is_error, f'{name} returned error')
                        actual = mcp_res.structured_content
                        self.assertIsNone(_first_difference(direct, actual))
                        self.assertEqual(
                            json.dumps(direct, ensure_ascii=False, sort_keys=True),
                            json.dumps(actual, ensure_ascii=False, sort_keys=True),
                        )
                self.assertEqual(engine.digest(doc), before_hash)

    def test_stdio_fastmcp_and_native_mcp_parity_on_real_qasper_with_guards(self):
        # Verify real stdio MCP server (serve_mcp.py with network guard + credential scrubber)
        # matches direct engine & native desktop MCP server on real QASPER mutated.zip.
        from fastmcp import Client
        from fastmcp.client.transports import StdioTransport

        expected_ledger = _direct_tool_call('ledger', self.qasper_doc)
        expected_facts = _direct_tool_call('facts', self.qasper_doc)

        # Inject fake credentials to confirm serve_mcp.py strips them and never leaks them.
        env_with_dummy_keys = _sanitized_env({
            'LUNHENG_API_KEY': 'dummy-never-used-key',
            'OPENAI_API_KEY': 'dummy-never-used-key',
        })
        transport = StdioTransport(
            command=sys.executable,
            args=['-B', '-X', 'utf8', str(SERVE_MCP_SCRIPT)],
            cwd=str(DEMO_ROOT),
            env=env_with_dummy_keys,
            keep_alive=False,
        )

        async def _call_stdio():
            async with Client(transport, init_timeout=60, timeout=120) as client:
                listed = await client.list_tools()
                ledger_res = await client.call_tool(
                    'lunheng_check_numeric_consistency', {'input': self.qasper_doc}
                )
                facts_res = await client.call_tool(
                    'lunheng_compute_facts', {'input': self.qasper_doc}
                )
                return [t.name for t in listed], ledger_res, facts_res

        tool_names, ledger_res, facts_res = asyncio.run(_call_stdio())
        self.assertEqual(sorted(tool_names), sorted(spec['name'] for spec in self.mcp_service.TOOL_SPECS))
        self.assertFalse(ledger_res.is_error)
        self.assertFalse(facts_res.is_error)
        self.assertIsNone(_first_difference(expected_ledger, ledger_res.structured_content))
        self.assertIsNone(_first_difference(expected_facts, facts_res.structured_content))
        self.assertEqual(
            json.dumps(expected_ledger, ensure_ascii=False, sort_keys=True),
            json.dumps(ledger_res.structured_content, ensure_ascii=False, sort_keys=True),
        )
        self.assertEqual(
            json.dumps(expected_facts, ensure_ascii=False, sort_keys=True),
            json.dumps(facts_res.structured_content, ensure_ascii=False, sort_keys=True),
        )
        self.assertNotIn('dummy-never-used-key', json.dumps(facts_res.structured_content, ensure_ascii=False))

        # Native dependency-free desktop MCP server parity on real QASPER mutated.zip
        with tempfile.TemporaryDirectory(prefix='lunheng-v5-native-mcp-') as tmp_dir:
            responses = run_client_session(tmp_dir, [
                ('tools/call', {'name': 'lunheng_check_numeric_consistency', 'arguments': {'input': self.qasper_doc}}),
                ('tools/call', {'name': 'lunheng_compute_facts', 'arguments': {'input': self.qasper_doc}}),
            ])
        self.assertFalse(responses[0].get('isError'))
        self.assertFalse(responses[1].get('isError'))
        self.assertIsNone(_first_difference(expected_ledger, responses[0]['structuredContent']))
        self.assertIsNone(_first_difference(expected_facts, responses[1]['structuredContent']))


class V5CleanEnvAuditReceiptTests(unittest.TestCase):
    """Verify demo/evidence/ecosystem/v5_clean_env_audit.json confirms 6/6 Hub packages passed cleanly."""

    def test_clean_env_audit_receipt_confirms_six_of_six_zero_secrets(self):
        self.assertTrue(
            AUDIT_RECEIPT_PATH.is_file(),
            f'Missing clean-env audit receipt: {AUDIT_RECEIPT_PATH}. Run tools/verify_all_ecosystem_clean.py first.',
        )
        receipt = json.loads(AUDIT_RECEIPT_PATH.read_text(encoding='utf-8'))
        self.assertEqual(receipt['schema_version'], 'lunheng.v5.clean-env-audit.v1')
        self.assertTrue(receipt['all_passed'])
        self.assertEqual(receipt['assets_expected'], 6)
        self.assertEqual(receipt['assets_verified'], 6)
        self.assertEqual(receipt['secrets_found_total'], 0)
        self.assertEqual(receipt['disallowed_entries_total'], 0)
        self.assertEqual(receipt['unexpected_zips'], [])
        self.assertEqual(set(receipt['secret_patterns_checked']), {'oc_sk_', 'gho_', 'ghp_', 'sk-ant-'})

        assets = receipt['assets']
        self.assertEqual(len(assets), 6)
        by_id = {item['asset_id']: item for item in assets}
        self.assertEqual(set(by_id), set(EXPECTED_HUB_ASSETS))

        for asset_id, (expected_type, expected_zip, expected_env) in EXPECTED_HUB_ASSETS.items():
            item = by_id[asset_id]
            with self.subTest(asset=asset_id):
                self.assertEqual(item['asset_type'], expected_type)
                self.assertEqual(item['zip_name'], expected_zip)
                self.assertEqual(item['python_env'], expected_env)
                self.assertTrue(item['passed'], item.get('errors'))
                self.assertTrue(item['crc_ok'])
                self.assertIsNone(item['bad_member'])
                self.assertEqual(item['exit_code'], 0)
                self.assertEqual(item['secret_hits'], [])
                self.assertEqual(item['disallowed_entries'], [])
                self.assertEqual(item['unsafe_paths'], [])
                self.assertEqual(item['errors'], [])
                self.assertGreater(item['entry_count'], 0)
                self.assertGreater(item['zip_size_bytes'], 0)
                self.assertGreater(item['elapsed_ms'], 0)
                self.assertRegex(item['zip_sha256'], SHA256_RE)
                for req_key, req_ok in item['required_files'].items():
                    self.assertTrue(req_ok, f'{asset_id} failed required check: {req_key}')

                # Cross-verify recorded SHA-256 and byte size against the actual ZIP on disk
                actual_zip = HUB_PACKAGES_DIR / expected_zip
                self.assertTrue(actual_zip.is_file())
                self.assertEqual(actual_zip.stat().st_size, item['zip_size_bytes'])
                actual_sha = hashlib.sha256(actual_zip.read_bytes()).hexdigest()
                self.assertEqual(actual_sha, item['zip_sha256'])


if __name__ == '__main__':
    unittest.main()
