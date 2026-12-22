# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Real MCP tool service exposing LunHeng's deterministic review checks.

The adapter is lossless by construction: every tool returns exactly the
payload produced by ``prototype.engine.audit_role`` or
``prototype.computed_facts.compute_facts`` for the submitted document, so an
MCP consumer and a direct in-process call observe identical fields, identical
hashes and identical statuses. The service never calls a model, never opens an
outbound network connection and never reads a credential.

Importing this module has no process-level side effects. The environment and
network guards are opt-in and live in ``demo/tools/serve_mcp.py``.
"""
from __future__ import annotations

import copy
from contextlib import redirect_stdout
import io
import json
import os
import socket
from typing import Annotated, Any

# FastMCP performs an optional update check against PyPI when the service
# starts. That is an outbound request the tool service must never make, and the
# network guard below deliberately fails closed, so the check is turned off
# before FastMCP is imported. The service therefore never phones home and
# never fails to start because of an unrelated library's housekeeping call.
os.environ.setdefault('FASTMCP_CHECK_FOR_UPDATES', 'off')
os.environ.setdefault('FASTMCP_SHOW_CLI_BANNER', 'false')

try:
    import fastmcp
    from fastmcp import FastMCP
    from fastmcp.exceptions import ToolError
    MCP_BACKEND = 'fastmcp'
except ImportError:
    fastmcp = None
    try:
        from mcp.server.fastmcp import FastMCP
        from mcp.server.fastmcp.exceptions import ToolError
        MCP_BACKEND = 'official-mcp-sdk'
    except ImportError:
        FastMCP = None
        MCP_BACKEND = 'pure-stdio-jsonrpc'

        class ToolError(Exception):
            pass

from prototype.computed_facts import compute_facts
from prototype.engine import audit_role, validate_input
from prototype.json_values import transport_numbers

if fastmcp is not None:
    try:  # Belt and braces: the setting is also disabled in-process.
        fastmcp.settings.check_for_updates = 'off'
    except Exception:  # pragma: no cover - depends on the FastMCP settings object
        pass

SERVER_NAME = 'lunheng-audit'
SERVER_VERSION = '1.1.0'

SERVER_INSTRUCTIONS = (
    '论衡 LunHeng 确定性审稿核验工具服务。每个工具只对调用方传入的稿件 JSON '
    '做确定性复算，不调用大模型、不联网、不访问凭据。返回值为结构化 JSON，'
    '与本地直接调用 prototype.engine.audit_role / prototype.computed_facts.compute_facts '
    '逐字段一致。输入必须包含 manuscript 与 experiment；非法输入会被拒绝并返回错误，'
    '不会崩溃。'
)

# The tool manifest is declared once so the executable entry point, the
# self-check mode and the integration test all agree on the same list.
TOOL_SPECS: tuple[dict[str, str], ...] = (
    {
        'name': 'lunheng_check_data_integrity',
        'role': 'data',
        'equivalent': "prototype.engine.audit_role('data', doc)",
        'description': (
            '数据完整性核验（确定性规则）。按样本 id 求训练集与测试集交集，检查样本泄漏或'
            '拆分证据不足。输入为完整稿件 JSON；返回与 audit_role("data", doc) 逐字段一致的'
            '结构化结果（id/name/method/findings/checks）。仅对上传记录负责，不联网、不调用模型。'
        ),
    },
    {
        'name': 'lunheng_check_statistics',
        'role': 'statistics',
        'equivalent': "prototype.engine.audit_role('statistics', doc)",
        'description': (
            '统计复核（确定性规则）。用测试逐行预测复算准确率，并与作者报告的准确率及其'
            '声明精度比对。输入为完整稿件 JSON；返回与 audit_role("statistics", doc) 逐字段'
            '一致的结构化结果。不验证数据真实性或统计显著性，不联网、不调用模型。'
        ),
    },
    {
        'name': 'lunheng_check_claim_scope',
        'role': 'scope',
        'equivalent': "prototype.engine.audit_role('scope', doc)",
        'description': (
            '主张边界核验（确定性规则）。把结构化 claim_scope 声明与样本来源站点覆盖对照，'
            '识别普遍适用主张超出当前样本覆盖的情况。输入为完整稿件 JSON；返回与 '
            'audit_role("scope", doc) 逐字段一致的结构化结果。不做自然语言蕴含判断。'
        ),
    },
    {
        'name': 'lunheng_check_references',
        'role': 'references',
        'equivalent': "prototype.engine.audit_role('references', doc)",
        'description': (
            '引文证据核验（确定性规则）。逐条处理参考文献的元数据与作者摘录，绑定主张/摘录'
            '内容哈希。未访问原文时一律标记为 unverified，绝不宣称已核验来源真实性。输入为'
            '完整稿件 JSON；返回与 audit_role("references", doc) 逐字段一致的结构化结果。'
        ),
    },
    {
        'name': 'lunheng_check_numeric_consistency',
        'role': 'ledger',
        'equivalent': "prototype.engine.audit_role('ledger', doc)",
        'description': (
            '数值一致性核验（确定性规则）。从稿件正文读出带逐字位置证据的数值主张，比较同一指标、'
            '同一数据划分的两处数值、正文准确率与“正确数/样本数”、各划分之和与总数、显著性结论'
            '与 p 值和阈值；段落为表格（kind="table"，可由 Word、LaTeX 或 Markdown 导入）时，按列头、行名与'
            '表题读出单元格，并与正文、其他表格交叉比较，检查表内各划分之和。输入为完整稿件 JSON；'
            '返回与 audit_role("ledger", doc) 逐字段一致的结构化'
            '结果（另含 ledger_hash、ledger_stats、pairs_not_compared、limitations）。多文件 LaTeX 工程经安全 ZIP '
            '导入后，锚点另含 source_path、source_sha256 和来源行范围。读不出角色、'
            '指标或数据划分的数字不比较；不判断哪一处正确，不联网、不调用模型。'
        ),
    },
    {
        'name': 'lunheng_compute_facts',
        'role': 'facts',
        'equivalent': 'prototype.computed_facts.compute_facts(doc)',
        'description': (
            '计算事实包（确定性复算）。计算准确率、两个类别的混淆矩阵、训练/测试 id 交集，'
            '并与报告准确率比对；输出带 input_hash 与 facts_hash 的结构化事实包，与 '
            'prototype.computed_facts.compute_facts(doc) 逐字段一致。只由当前上传记录确定性'
            '计算，不验证数据真实性、全文覆盖或科学结论。'
        ),
    },
)

# JSON Schema of the accepted submission document. It mirrors the rules that
# prototype.engine.validate_input enforces, so an MCP client can validate a
# payload before sending it. The runtime type stays ``dict[str, Any]``: the
# document is forwarded to the engine untouched, which keeps the MCP result
# bit-identical to a direct in-process call.
DOCUMENT_SCHEMA: dict[str, Any] = {
    'type': 'object',
    'title': 'LunHengSubmission',
    'description': (
        '论衡稿件文档对象本身（不要嵌套在 document 键下）。必须包含 manuscript 与 '
        'experiment；references 可选。字段语义与 prototype/engine.py 的 validate_input 一致。'
    ),
    'required': ['manuscript', 'experiment'],
    'additionalProperties': True,
    'properties': {
        'manuscript': {
            'type': 'object',
            'description': '稿件结构化声明。',
            'additionalProperties': True,
            'required': ['paragraphs'],
            'properties': {
                'title': {'type': 'string', 'description': '稿件标题。'},
                'claim_scope': {
                    'type': 'string',
                    'enum': ['local', 'global', 'unspecified'],
                    'description': '主张范围声明；缺省为 unspecified。',
                },
                'paragraphs': {
                    'type': 'array',
                    'description': '稿件段落，id 必须唯一且非空。',
                    'maxItems': 10000,
                    'items': {
                        'type': 'object',
                        'additionalProperties': True,
                        'required': ['id', 'text'],
                        'properties': {
                            'id': {'type': 'string', 'minLength': 1, 'description': '段落唯一编号。'},
                            'text': {'type': 'string', 'description': '段落原文。'},
                        },
                    },
                },
            },
        },
        'experiment': {
            'type': 'object',
            'description': '实验的逐行记录与拆分清单。',
            'additionalProperties': True,
            'required': ['test_rows'],
            'properties': {
                'train_ids': {
                    'type': 'array',
                    'description': '训练集样本 id 清单，不得重复。',
                    'items': {'type': 'string', 'minLength': 1},
                },
                'test_rows': {
                    'type': 'array',
                    'description': '测试集逐行预测记录，id 不得重复。',
                    'maxItems': 10000,
                    'items': {
                        'type': 'object',
                        'additionalProperties': True,
                        'required': ['id', 'y_true', 'y_pred'],
                        'properties': {
                            'id': {'type': 'string', 'minLength': 1, 'description': '样本唯一编号。'},
                            'y_true': {'type': 'integer', 'enum': [0, 1], 'description': '真实标签。'},
                            'y_pred': {'type': 'integer', 'enum': [0, 1], 'description': '预测标签。'},
                        },
                    },
                },
                'reported_accuracy': {
                    'type': ['number', 'null'],
                    'minimum': 0,
                    'maximum': 1,
                    'description': '作者报告的准确率；缺省表示未报告。',
                },
                'reported_accuracy_decimals': {
                    'type': ['integer', 'null'],
                    'minimum': 0,
                    'maximum': 12,
                    'description': '作者声明的报告精度位数；给出时必须同时给出 reported_accuracy。',
                },
                'sites': {
                    'type': 'array',
                    'description': '样本来源站点。',
                    'items': {'type': 'string', 'minLength': 1},
                },
            },
        },
        'references': {
            'type': 'array',
            'description': '作者提供的参考文献条目。',
            'maxItems': 10000,
            'items': {
                'type': 'object',
                'additionalProperties': True,
                'required': ['id'],
                'properties': {
                    'id': {'type': 'string', 'minLength': 1, 'description': '参考文献唯一编号。'},
                    'title': {'type': 'string', 'description': '标题（作者提供，未解析）。'},
                    'doi': {'type': 'string', 'description': 'DOI（作者提供，未解析）。'},
                    'excerpt': {'type': 'string', 'description': '作者提供的原文摘录。'},
                    'paragraph_id': {'type': 'string', 'minLength': 1, 'description': '该引文支撑的段落 id。'},
                },
            },
        },
    },
}

try:  # pydantic ships with fastmcp; the fallback keeps the module importable.
    from pydantic.json_schema import WithJsonSchema

    DocumentInput = Annotated[dict[str, Any], WithJsonSchema(DOCUMENT_SCHEMA)]
except ImportError:  # pragma: no cover - only reached without pydantic
    DocumentInput = dict[str, Any]


def _document(payload: Any) -> dict[str, Any]:
    """Return the submitted document or raise a client-facing rejection."""
    if not isinstance(payload, dict):
        raise ToolError('输入必须为稿件 JSON 对象。')
    if 'manuscript' not in payload and 'experiment' not in payload and 'document' in payload:
        raise ToolError('input 必须直接是稿件文档对象，不要嵌套在 document 键下。')
    return payload


def _audit(role: str, payload: Any) -> dict[str, Any]:
    """Run one deterministic role check and return the engine payload."""
    document = _document(payload)
    try:
        validate_input(document)
        # transport_numbers is idempotent and already applied inside the
        # engine; repeating it at the transport boundary guarantees that the
        # bytes a browser hashes match the bytes this server returns.
        return transport_numbers(audit_role(role, copy.deepcopy(document)))
    except ValueError as exc:
        raise ToolError(str(exc)) from None
    except Exception as exc:  # pragma: no cover - defensive, never leaks internals
        raise ToolError(f'核验失败：{type(exc).__name__}') from None


def _facts(payload: Any) -> dict[str, Any]:
    """Compute the deterministic fact bundle and return the engine payload."""
    document = _document(payload)
    try:
        return transport_numbers(compute_facts(copy.deepcopy(document)))
    except ValueError as exc:
        raise ToolError(str(exc)) from None
    except Exception as exc:  # pragma: no cover - defensive, never leaks internals
        raise ToolError(f'计算失败：{type(exc).__name__}') from None


SUPPORTED_MCP_PROTOCOL_VERSIONS = ('2024-11-05', '2025-03-26')


def _mcp_input_schema() -> dict[str, Any]:
    return {'type': 'object', 'properties': {'input': DOCUMENT_SCHEMA}, 'required': ['input'], 'additionalProperties': False}


def _mcp_output_schema() -> dict[str, Any]:
    return {'type': 'object'}


class _PureToolInfo:
    def __init__(self, spec: dict[str, str]):
        self.name = spec['name']
        self.description = spec['description']

    def to_mcp_tool(self):
        from types import SimpleNamespace
        return SimpleNamespace(inputSchema=_mcp_input_schema(), outputSchema=_mcp_output_schema())


class PureStdioMCPServer:
    """Zero-dependency UTF-8 newline-delimited JSON-RPC MCP server for minimal embedded runtimes."""

    def __init__(self):
        self.name = SERVER_NAME
        self.version = SERVER_VERSION

    async def list_tools(self) -> list[_PureToolInfo]:
        return [_PureToolInfo(spec) for spec in TOOL_SPECS]

    def _call_tool(self, params: dict[str, Any]) -> dict[str, Any]:
        name = str(params.get('name') or '')
        spec = next((t for t in TOOL_SPECS if t['name'] == name), None)
        if spec is None:
            return {'content': [{'type': 'text', 'text': f'未知工具: {name}'}], 'isError': True}
        args = params.get('arguments')
        if not isinstance(args, dict) or set(args.keys()) != {'input'}:
            return {
                'content': [{'type': 'text', 'text': 'MCP 参数约定要求 arguments 为仅含 "input" 的对象。'}],
                'isError': True,
            }
        payload = args['input']
        try:
            with redirect_stdout(io.StringIO()):
                out = _facts(payload) if spec['role'] == 'facts' else _audit(spec['role'], payload)
            return {
                'content': [{'type': 'text', 'text': json.dumps(out, ensure_ascii=False)}],
                'structuredContent': out,
                'isError': False,
            }
        except ToolError as exc:
            return {'content': [{'type': 'text', 'text': str(exc)}], 'isError': True}
        except Exception as exc:
            return {'content': [{'type': 'text', 'text': f'核验异常：{type(exc).__name__}'}], 'isError': True}

    def _dispatch(self, msg: Any) -> dict[str, Any] | None:
        if not isinstance(msg, dict) or msg.get('jsonrpc') != '2.0' or not isinstance(msg.get('method'), str):
            mid = msg.get('id') if isinstance(msg, dict) else None
            if isinstance(msg, dict) and mid is None and isinstance(msg.get('method'), str) and msg['method'].startswith('notifications/'):
                return None
            return {'jsonrpc': '2.0', 'id': mid, 'error': {'code': -32600, 'message': 'Invalid Request'}}
        method = msg['method']
        mid = msg.get('id')
        params = msg.get('params', {})
        if params is not None and not isinstance(params, dict):
            if mid is None:
                return None
            return {'jsonrpc': '2.0', 'id': mid, 'error': {'code': -32602, 'message': 'Invalid params: expected object'}}
        params = params or {}
        try:
            if method == 'initialize':
                req_ver = params.get('protocolVersion')
                ver = req_ver if req_ver in SUPPORTED_MCP_PROTOCOL_VERSIONS else SUPPORTED_MCP_PROTOCOL_VERSIONS[0]
                body = {
                    'protocolVersion': ver,
                    'capabilities': {'tools': {'listChanged': False}},
                    'serverInfo': {'name': self.name, 'version': self.version},
                }
            elif method == 'ping':
                body = {}
            elif method == 'tools/list':
                body = {
                    'tools': [
                        {
                            'name': t['name'], 'description': t['description'],
                            'inputSchema': _mcp_input_schema(), 'outputSchema': _mcp_output_schema(),
                        }
                        for t in TOOL_SPECS
                    ]
                }
            elif method == 'tools/call':
                body = self._call_tool(params)
            else:
                if mid is None:
                    return None
                return {'jsonrpc': '2.0', 'id': mid, 'error': {'code': -32601, 'message': f'Method not found: {method}'}}
        except Exception as exc:
            if mid is None:
                return None
            return {'jsonrpc': '2.0', 'id': mid, 'error': {'code': -32603, 'message': f'Internal error ({type(exc).__name__})'}}
        if mid is None:
            return None
        return {'jsonrpc': '2.0', 'id': mid, 'result': body}

    @staticmethod
    def _write_message(stream: Any, payload: dict[str, Any]) -> None:
        data = (json.dumps(payload, ensure_ascii=False) + '\n').encode('utf-8')
        try:
            stream.write(data)
        except TypeError:
            stream.write(data.decode('utf-8'))
        stream.flush()

    def run(self, transport: str = 'stdio') -> None:
        import sys as _sys
        in_stream = getattr(_sys.stdin, 'buffer', _sys.stdin)
        out_stream = getattr(_sys.stdout, 'buffer', _sys.stdout)
        for raw in in_stream:
            try:
                text = raw.decode('utf-8') if isinstance(raw, (bytes, bytearray)) else str(raw)
                msg = json.loads(text.strip())
            except Exception:
                self._write_message(out_stream, {'jsonrpc': '2.0', 'id': None, 'error': {'code': -32700, 'message': 'Parse error'}})
                continue
            try:
                res = self._dispatch(msg)
            except Exception as exc:
                mid = msg.get('id') if isinstance(msg, dict) else None
                res = {'jsonrpc': '2.0', 'id': mid, 'error': {'code': -32603, 'message': type(exc).__name__}}
            if res is not None:
                self._write_message(out_stream, res)


def build_server() -> Any:
    """Create the MCP server with the six LunHeng review tools registered."""
    if MCP_BACKEND == 'pure-stdio-jsonrpc' or FastMCP is None:
        return PureStdioMCPServer()
    if MCP_BACKEND == 'fastmcp':
        server = FastMCP(name=SERVER_NAME, version=SERVER_VERSION, instructions=SERVER_INSTRUCTIONS)
    else:
        server = FastMCP(name=SERVER_NAME, instructions=SERVER_INSTRUCTIONS)

    @server.tool(name='lunheng_check_data_integrity',
                 description=TOOL_SPECS[0]['description'])
    def lunheng_check_data_integrity(input: DocumentInput) -> dict[str, Any]:
        return _audit('data', input)

    @server.tool(name='lunheng_check_statistics',
                 description=TOOL_SPECS[1]['description'])
    def lunheng_check_statistics(input: DocumentInput) -> dict[str, Any]:
        return _audit('statistics', input)

    @server.tool(name='lunheng_check_claim_scope',
                 description=TOOL_SPECS[2]['description'])
    def lunheng_check_claim_scope(input: DocumentInput) -> dict[str, Any]:
        return _audit('scope', input)

    @server.tool(name='lunheng_check_references',
                 description=TOOL_SPECS[3]['description'])
    def lunheng_check_references(input: DocumentInput) -> dict[str, Any]:
        return _audit('references', input)

    @server.tool(name='lunheng_check_numeric_consistency',
                 description=TOOL_SPECS[4]['description'])
    def lunheng_check_numeric_consistency(input: DocumentInput) -> dict[str, Any]:
        return _audit('ledger', input)

    @server.tool(name='lunheng_compute_facts',
                 description=TOOL_SPECS[5]['description'])
    def lunheng_compute_facts(input: DocumentInput) -> dict[str, Any]:
        return _facts(input)

    return server


_ORIGINAL_CONNECT = socket.socket.connect
_ORIGINAL_CONNECT_EX = socket.socket.connect_ex
_ORIGINAL_CREATE_CONNECTION = socket.create_connection

NETWORK_MESSAGE = 'Network access is disabled in the LunHeng MCP tool service.'


def _is_loopback(address) -> bool:
    """True for the loopback addresses asyncio needs for its own IPC."""
    host = None
    if isinstance(address, tuple) and address:
        host = address[0]
    elif isinstance(address, str):
        host = address
    if not isinstance(host, str):
        return False
    return host in ('127.0.0.1', '::1', 'localhost') or host.startswith('127.')


def _local_connect(sock, address):
    """Allow only the loopback socket pair that asyncio needs on Windows."""
    if _is_loopback(address):
        return _ORIGINAL_CONNECT(sock, address)
    raise RuntimeError(NETWORK_MESSAGE)


def _local_connect_ex(sock, address):
    if _is_loopback(address):
        return _ORIGINAL_CONNECT_EX(sock, address)
    raise RuntimeError(NETWORK_MESSAGE)


def _local_create_connection(address, *args, **kwargs):
    if _is_loopback(address):
        return _ORIGINAL_CREATE_CONNECTION(address, *args, **kwargs)
    raise RuntimeError(NETWORK_MESSAGE)


def install_network_guard() -> dict[str, Any]:
    """Block outbound connections; loopback stays available for asyncio IPC."""
    socket.socket.connect = _local_connect
    socket.socket.connect_ex = _local_connect_ex
    socket.create_connection = _local_create_connection
    return {'network_access': 'external-disabled; loopback-only for asyncio IPC'}
