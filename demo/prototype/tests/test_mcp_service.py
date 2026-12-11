# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Real MCP client round-trip against the LunHeng MCP tool service.

The client starts ``demo/tools/serve_mcp.py`` over stdio, calls every tool with
a real document and compares the structured result field by field with the
in-process ``prototype.engine.audit_role`` / ``prototype.computed_facts``
result. The comparison is type strict: ``1`` and ``1.0`` are different bytes
for the browser-bound hash and therefore different values here.
"""
from __future__ import annotations

import asyncio
import copy
import importlib.util
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

from prototype import engine

DEMO_ROOT = Path(__file__).resolve().parents[2]
SERVER_SCRIPT = DEMO_ROOT / 'tools' / 'serve_mcp.py'
FASTMCP_AVAILABLE = importlib.util.find_spec('fastmcp') is not None

# tool name -> engine role ('facts' means prototype.computed_facts.compute_facts)
EXPECTED_TOOLS = {
    'lunheng_check_data_integrity': 'data',
    'lunheng_check_statistics': 'statistics',
    'lunheng_check_claim_scope': 'scope',
    'lunheng_check_references': 'references',
    'lunheng_check_numeric_consistency': 'ledger',
    'lunheng_compute_facts': 'facts',
}


def _direct_result(tool_name: str, document: dict) -> dict:
    """The same computation the MCP tool claims to perform."""
    if EXPECTED_TOOLS[tool_name] == 'facts':
        from prototype.computed_facts import compute_facts
        return compute_facts(copy.deepcopy(document))
    return engine.audit_role(EXPECTED_TOOLS[tool_name], copy.deepcopy(document))


def _first_difference(expected, actual, path='$'):
    """Return a human readable difference path, or None when identical."""
    if type(expected) is not type(actual):
        return f'{path}: 类型 {type(expected).__name__} != {type(actual).__name__}'
    if isinstance(expected, dict):
        if set(expected) != set(actual):
            missing = sorted(set(expected) - set(actual))
            extra = sorted(set(actual) - set(expected))
            return f'{path}: 键不同 缺少={missing} 多出={extra}'
        for key in expected:
            found = _first_difference(expected[key], actual[key], f'{path}.{key}')
            if found:
                return found
        return None
    if isinstance(expected, list):
        if len(expected) != len(actual):
            return f'{path}: 长度 {len(expected)} != {len(actual)}'
        for index, (left, right) in enumerate(zip(expected, actual)):
            found = _first_difference(left, right, f'{path}[{index}]')
            if found:
                return found
        return None
    if expected != actual:
        return f'{path}: {expected!r} != {actual!r}'
    return None


class McpServiceDirectCallTests(unittest.TestCase):
    """The adapter functions themselves, called in process."""

    @classmethod
    def setUpClass(cls):
        if not FASTMCP_AVAILABLE:
            raise unittest.SkipTest('fastmcp 未安装；MCP 工具服务不可用。')
        from prototype import mcp_service
        cls.mcp_service = mcp_service

    def setUp(self):
        self.document = engine.sample_input()

    def test_tool_manifest_is_exactly_the_six_declared_tools(self):
        names = [spec['name'] for spec in self.mcp_service.TOOL_SPECS]
        self.assertEqual(sorted(names), sorted(EXPECTED_TOOLS))
        self.assertEqual(len(names), len(set(names)))
        for spec in self.mcp_service.TOOL_SPECS:
            self.assertTrue(spec['description'].strip())
            self.assertIn(spec['equivalent'], ('prototype.engine.audit_role(\'data\', doc)',
                                              'prototype.engine.audit_role(\'statistics\', doc)',
                                              'prototype.engine.audit_role(\'scope\', doc)',
                                              'prototype.engine.audit_role(\'references\', doc)',
                                              'prototype.engine.audit_role(\'ledger\', doc)',
                                              'prototype.computed_facts.compute_facts(doc)'))

    def test_every_tool_matches_the_direct_engine_call(self):
        for tool_name in EXPECTED_TOOLS:
            with self.subTest(tool=tool_name):
                produced = self._invoke(tool_name, self.document)
                expected = _direct_result(tool_name, self.document)
                self.assertIsNone(_first_difference(expected, produced))

    def _invoke(self, tool_name, document):
        """Call the registered tool function the way the MCP server would."""
        from fastmcp.exceptions import ToolError
        server = self.mcp_service.build_server()
        tools = asyncio.run(server.list_tools())
        matches = [tool for tool in tools if tool.name == tool_name]
        self.assertEqual(len(matches), 1)
        try:
            result = asyncio.run(matches[0].run({'input': document}))
        except ToolError as exc:
            raise AssertionError(f'{tool_name} 意外失败：{exc}') from None
        if result.is_error:
            raise AssertionError(f'{tool_name} 返回错误：{result.content}')
        return result.structured_content

    def test_invalid_input_is_rejected_instead_of_crashing(self):
        from fastmcp.exceptions import ToolError
        server = self.mcp_service.build_server()
        tools = asyncio.run(server.list_tools())
        broken = [tool for tool in tools if tool.name == 'lunheng_check_data_integrity'][0]
        with self.assertRaises(ToolError):
            asyncio.run(broken.run({'input': {'manuscript': {'paragraphs': [{'id': '', 'text': 'x'}]},
                                              'experiment': {'test_rows': []}}}))
        with self.assertRaises(ToolError):
            asyncio.run(broken.run({'input': {'document': self.document}}))

    def test_document_is_not_mutated_by_the_adapter(self):
        before = engine.digest(self.document)
        self._invoke('lunheng_check_data_integrity', self.document)
        self._invoke('lunheng_compute_facts', self.document)
        self.assertEqual(engine.digest(self.document), before)


@unittest.skipUnless(FASTMCP_AVAILABLE, 'fastmcp 未安装；MCP 客户端不可用。')
class McpStdioClientTests(unittest.TestCase):
    """A real MCP client drives the real stdio server process."""

    @classmethod
    def setUpClass(cls):
        from fastmcp import Client
        from fastmcp.client.transports import StdioTransport
        if not SERVER_SCRIPT.is_file():
            raise unittest.SkipTest(f'MCP 服务入口不存在：{SERVER_SCRIPT}')
        cls.loop = asyncio.new_event_loop()
        # Interpreter flags must precede the script path, so the generic stdio
        # transport is used instead of the script-only convenience wrapper.
        transport = StdioTransport(command=sys.executable,
                                   args=['-B', '-X', 'utf8', str(SERVER_SCRIPT)],
                                   cwd=str(DEMO_ROOT),
                                   keep_alive=False)

        async def start():
            client = Client(transport, init_timeout=60, timeout=120)
            await client.__aenter__()
            return client

        try:
            cls.client = cls.loop.run_until_complete(start())
        except Exception as exc:  # pragma: no cover - environment dependent
            cls.loop.close()
            raise unittest.SkipTest(f'fastmcp stdio 客户端无法拉起 MCP 服务：{exc}') from None
        cls.document = engine.sample_input()

    @classmethod
    def tearDownClass(cls):
        client = getattr(cls, 'client', None)
        if client is not None:
            try:
                cls.loop.run_until_complete(client.__aexit__(None, None, None))
            except Exception:  # pragma: no cover - best effort cleanup
                pass
        loop = getattr(cls, 'loop', None)
        if loop is not None:
            loop.close()

    def _run(self, coroutine):
        return self.loop.run_until_complete(coroutine)

    def test_server_exposes_exactly_the_expected_tool_list(self):
        tools = self._run(self.client.list_tools())
        names = sorted(tool.name for tool in tools)
        self.assertEqual(names, sorted(EXPECTED_TOOLS))
        for tool in tools:
            with self.subTest(tool=tool.name):
                self.assertTrue((tool.description or '').strip())
                self.assertIn('input', tool.inputSchema.get('properties', {}))
                self.assertEqual(tool.inputSchema.get('required'), ['input'])
                schema = tool.inputSchema['properties']['input']
                self.assertEqual(schema.get('type'), 'object')
                self.assertEqual(sorted(schema.get('required', [])), ['experiment', 'manuscript'])

    def test_every_tool_result_is_field_by_field_equal_to_the_direct_call(self):
        async def scenario():
            results = {}
            for name in EXPECTED_TOOLS:
                results[name] = await self.client.call_tool(name, {'input': self.document})
            return results

        results = self._run(scenario())
        for name, result in results.items():
            with self.subTest(tool=name):
                self.assertFalse(result.is_error)
                payload = result.data
                self.assertIsInstance(payload, dict)
                self.assertEqual(payload, result.structured_content)
                expected = _direct_result(name, self.document)
                self.assertIsNone(_first_difference(expected, payload))
                # The transport must not change the bytes a browser hashes.
                self.assertEqual(json.dumps(expected, ensure_ascii=False, sort_keys=True),
                                 json.dumps(payload, ensure_ascii=False, sort_keys=True))

    def test_computed_facts_hash_and_input_hash_survive_the_transport(self):
        async def scenario():
            return await self.client.call_tool('lunheng_compute_facts', {'input': self.document})

        result = self._run(scenario())
        self.assertFalse(result.is_error)
        expected = _direct_result('lunheng_compute_facts', self.document)
        self.assertEqual(result.data['facts_hash'], expected['facts_hash'])
        self.assertEqual(result.data['input_hash'], expected['input_hash'])
        self.assertEqual(result.data['schema_version'], 'lunheng.computed-facts.v1')

    def test_repeated_calls_are_deterministic(self):
        async def scenario():
            first = await self.client.call_tool('lunheng_check_statistics', {'input': self.document})
            second = await self.client.call_tool('lunheng_check_statistics', {'input': self.document})
            return first, second

        first, second = self._run(scenario())
        self.assertFalse(first.is_error)
        self.assertFalse(second.is_error)
        self.assertEqual(first.data, second.data)

    def test_invalid_input_is_rejected_and_the_server_stays_alive(self):
        async def scenario():
            rejected = await self.client.call_tool(
                'lunheng_check_data_integrity',
                {'input': {'manuscript': {'paragraphs': [{'id': '', 'text': 'x'}]},
                           'experiment': {'test_rows': []}}},
                raise_on_error=False)
            wrong_type = await self.client.call_tool(
                'lunheng_check_statistics', {'input': 'not-an-object'}, raise_on_error=False)
            missing_key = await self.client.call_tool(
                'lunheng_check_claim_scope', {}, raise_on_error=False)
            alive = await self.client.call_tool(
                'lunheng_check_data_integrity', {'input': self.document}, raise_on_error=False)
            return rejected, wrong_type, missing_key, alive

        rejected, wrong_type, missing_key, alive = self._run(scenario())
        for label, result in (('规则拒绝', rejected), ('类型错误', wrong_type), ('缺参数', missing_key)):
            with self.subTest(case=label):
                self.assertTrue(result.is_error)
                text = ' '.join(getattr(block, 'text', '') for block in result.content)
                self.assertTrue(text.strip())
        self.assertFalse(alive.is_error)
        self.assertEqual(alive.data, _direct_result('lunheng_check_data_integrity', self.document))

    def test_service_never_exposes_a_credential(self):
        async def scenario():
            result = await self.client.call_tool('lunheng_compute_facts', {'input': self.document})
            return result

        result = self._run(scenario())
        text = json.dumps(result.data, ensure_ascii=False)
        for marker in ('api_key', 'API_KEY', 'authorization', 'Bearer', 'sk-'):
            self.assertNotIn(marker, text)


@unittest.skipUnless(FASTMCP_AVAILABLE, 'fastmcp 未安装；MCP 工具服务不可用。')
class McpServiceIsolationTests(unittest.TestCase):
    """The server process must not reach the network and must hold no credential.

    Both checks run in a child process so that the guard and the environment
    sanitiser can never leak into the rest of the test session.
    """

    def _child(self, code, env=None):
        environment = dict(os.environ)
        environment.update(env or {})
        environment['PYTHONIOENCODING'] = 'utf-8'
        environment['PYTHONDONTWRITEBYTECODE'] = '1'
        return subprocess.run([sys.executable, '-B', '-X', 'utf8', '-c', code],
                              cwd=str(DEMO_ROOT), env=environment, text=True,
                              encoding='utf-8', capture_output=True, timeout=120)

    def test_network_guard_blocks_outbound_connections_but_keeps_loopback(self):
        code = (
            'import json, socket\n'
            'from prototype import mcp_service\n'
            'mcp_service.install_network_guard()\n'
            'blocked = None\n'
            'try:\n'
            '    socket.create_connection(("93.184.216.34", 80), timeout=1)\n'
            'except RuntimeError as exc:\n'
            '    blocked = str(exc)\n'
            'except Exception as exc:\n'
            '    blocked = "WRONG:" + type(exc).__name__\n'
            'listener = socket.socket()\n'
            'listener.bind(("127.0.0.1", 0))\n'
            'listener.listen(1)\n'
            'loopback = None\n'
            'try:\n'
            '    socket.create_connection(listener.getsockname(), timeout=2).close()\n'
            '    loopback = "ok"\n'
            'except Exception as exc:\n'
            '    loopback = "FAILED:" + type(exc).__name__\n'
            'finally:\n'
            '    listener.close()\n'
            'print(json.dumps({"blocked": blocked, "loopback": loopback}))\n'
        )
        result = self._child(code)
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout.strip().splitlines()[-1])
        self.assertIn('Network access is disabled', report['blocked'] or '')
        self.assertEqual(report['loopback'], 'ok')

    def test_server_process_drops_credential_environment_variables(self):
        env = {'LUNHENG_API_KEY': 'not-a-real-key', 'ANTHROPIC_API_KEY': 'not-a-real-key'}
        result = self._child('import runpy, sys; sys.argv=["serve_mcp.py", "--check", "--json"];'
                             ' runpy.run_path("tools/serve_mcp.py", run_name="__main__")', env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload['tool_count'], len(EXPECTED_TOOLS))
        removed = payload['credential_env_removed']
        self.assertIn('LUNHENG_API_KEY', removed)
        self.assertIn('ANTHROPIC_API_KEY', removed)
        self.assertNotIn('not-a-real-key', result.stdout)

    def test_self_check_lists_every_expected_tool_with_a_schema(self):
        result = self._child('import runpy, sys; sys.argv=["serve_mcp.py", "--check", "--json"];'
                             ' runpy.run_path("tools/serve_mcp.py", run_name="__main__")')
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload['transport'], 'stdio')
        self.assertEqual(sorted(entry['name'] for entry in payload['tools']),
                         sorted(EXPECTED_TOOLS))
        for entry in payload['tools']:
            with self.subTest(tool=entry['name']):
                self.assertTrue(entry['description'].strip())
                schema = entry['input_schema']
                self.assertEqual(schema.get('required'), ['input'])
                self.assertIn('manuscript', schema['properties']['input']['properties'])
                self.assertIn('experiment', schema['properties']['input']['properties'])


if __name__ == '__main__':
    unittest.main()
