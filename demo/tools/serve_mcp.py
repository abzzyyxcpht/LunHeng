# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Executable entry point for the LunHeng MCP tool service (stdio transport).

Usage
-----
    .venv\\Scripts\\python.exe tools\\serve_mcp.py            # serve over stdio
    .venv\\Scripts\\python.exe tools\\serve_mcp.py --check    # list tools and exit

The serving mode speaks JSON-RPC on stdout, so every human-readable line goes
to stderr. The process reads no credential, drops credential-shaped
environment variables and blocks outbound network connections; the only
documents it ever sees are the ones a client sends over stdio.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from prototype import mcp_service  # noqa: E402 - the demo root must be on sys.path first

# Credential-shaped environment variables are removed before the server starts
# so that nothing in the process (or a dependency it imports) can pick them up.
CREDENTIAL_MARKERS = ('API_KEY', 'API_TOKEN', 'ACCESS_TOKEN', 'SECRET', 'PASSWORD',
                       'CREDENTIAL', 'AUTH_TOKEN')


def sanitize_environment() -> list[str]:
    """Remove credential-shaped environment variables; return removed names only."""
    removed = []
    for key in list(os.environ):
        upper = key.upper()
        if any(marker in upper for marker in CREDENTIAL_MARKERS):
            removed.append(key)
            os.environ.pop(key, None)
    return sorted(removed)


def _startup_lines(server, transport: str) -> list[str]:
    names = [spec['name'] for spec in mcp_service.TOOL_SPECS]
    return [
        f'论衡 LunHeng MCP 工具服务已启动：transport={transport}，port=none（stdio 传输不占用端口）。',
        f'服务名={getattr(server, "name", mcp_service.SERVER_NAME)}，工具数量={len(names)}。',
        '工具清单：' + '、'.join(names),
    ]


async def _tool_manifest(server) -> list[dict]:
    """Describe every registered tool with its MCP-native JSON schemas."""
    tools = await server.list_tools()
    manifest = []
    for tool in tools:
        mcp_tool = tool.to_mcp_tool() if hasattr(tool, 'to_mcp_tool') else tool
        input_schema = getattr(mcp_tool, 'inputSchema', None) or getattr(mcp_tool, 'input_schema', None)
        manifest.append({
            'name': tool.name,
            'description': tool.description,
            'input_schema': input_schema,
            'output_schema': getattr(mcp_tool, 'outputSchema', None),
        })
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description='论衡 LunHeng MCP 工具服务（stdio）')
    parser.add_argument('--check', action='store_true',
                        help='自检模式：列出工具与 schema 后退出，不启动服务。')
    parser.add_argument('--json', action='store_true',
                        help='以 JSON 输出自检结果。')
    args = parser.parse_args()

    removed = sanitize_environment()
    server = mcp_service.build_server()

    if args.check:
        manifest = asyncio.run(_tool_manifest(server))
        payload = {'schema_version': 'lunheng.mcp.check.v1', 'transport': 'stdio',
                   'server': getattr(server, 'name', mcp_service.SERVER_NAME),
                   'server_version': mcp_service.SERVER_VERSION,
                   'tool_count': len(manifest),
                   'tools': manifest,
                   'credential_env_removed': removed}
        if args.json:
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            print(f"服务={payload['server']} {payload['server_version']}，transport=stdio，"
                  f"port=none，工具数量={payload['tool_count']}。")
            for entry in manifest:
                print(f"- {entry['name']}")
                print(f"    描述：{entry['description']}")
                print(f"    输入 schema：{json.dumps(entry['input_schema'], ensure_ascii=False)}")
            print(f"已移除的凭据环境变量名：{removed or '无'}")
        return 0

    guard = mcp_service.install_network_guard()
    for line in _startup_lines(server, 'stdio'):
        print(line, file=sys.stderr)
    print(f"网络策略：{guard['network_access']}", file=sys.stderr)
    print(f"已移除的凭据环境变量名：{removed or '无'}", file=sys.stderr)
    sys.stderr.flush()
    server.run(transport='stdio')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
