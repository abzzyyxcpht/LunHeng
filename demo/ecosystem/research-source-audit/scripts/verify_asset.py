"""在无桌面、无模型配置的消费目录中实测 Skill 的 CLI/MCP 调用链。"""
from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def _environment(repo, folder):
    env = {key: value for key, value in os.environ.items()
           if not key.upper().endswith(('API_KEY', 'API_TOKEN', 'ACCESS_TOKEN'))}
    env.update(PYTHONPATH=str(repo), PYTHONDONTWRITEBYTECODE='1', PYTHONIOENCODING='utf-8',
               LOCALAPPDATA=str(folder))
    return env


def verify(repo, output):
    repo = Path(repo).resolve()
    asset = Path(__file__).resolve().parents[1]
    defect = asset / 'examples/auditprobe-defect.zip'
    repaired = asset / 'examples/auditprobe-repaired.zip'
    real_project = repo / 'prototype/data/real_sources/dev/2105-03011/mutated.zip'
    if not all(path.is_file() for path in (repo / 'prototype/server.py', defect, repaired, real_project)):
        raise ValueError('缺少论衡源码或资产示例。请按 SKILL.md 准备完整个人仓库。')
    sys.path.insert(0, str(repo))
    from prototype import engine
    from prototype.desktop_integrations import run_client_session
    from prototype.ingest import ingest_document

    real_document = ingest_document(real_project.name, real_project.read_bytes())['document']
    expected = engine.audit_role('ledger', real_document)
    with tempfile.TemporaryDirectory(prefix='lunheng-skill-consumer-') as directory:
        folder = Path(directory)
        env = _environment(repo, folder)
        first, second = folder / 'first.json', folder / 'second.json'
        command = [sys.executable, '-B', '-X', 'utf8', '-m', 'prototype.cli']
        initial = subprocess.run(command + ['check', str(defect), '--audit', str(first), '--no-git'],
                                 cwd=folder, env=env, capture_output=True, timeout=60)
        if initial.returncode != 1:
            raise ValueError('CLI 缺陷示例没有返回已确认工单的退出码 1。')
        recheck = subprocess.run(command + ['recheck', str(repaired), '--previous', str(first),
                                            '--response', '修复合成探针。', '--audit', str(second), '--no-git'],
                                 cwd=folder, env=env, capture_output=True, timeout=60)
        if recheck.returncode or '本轮关闭 1 项' not in recheck.stdout.decode('utf-8'):
            raise ValueError('CLI 修复示例没有关闭目标工单。')
        checked = subprocess.run(command + ['verify', str(second)], cwd=folder, env=env,
                                 capture_output=True, timeout=60)
        if checked.returncode:
            raise ValueError('CLI 审计链校验失败。')

        from fastmcp import Client
        from fastmcp.client.transports import StdioTransport
        from fastmcp.exceptions import ToolError
        transport = StdioTransport(command=sys.executable,
                                   args=['-B', '-X', 'utf8', str(repo / 'tools/serve_mcp.py')],
                                   cwd=str(folder), keep_alive=False)

        async def fastmcp():
            async with Client(transport, init_timeout=60, timeout=120) as client:
                try:
                    await client.call_tool('lunheng_check_numeric_consistency', {'input': {}})
                except ToolError:
                    pass
                else:
                    raise ValueError('FastMCP 非法输入未被拒绝。')
                response = await client.call_tool('lunheng_check_numeric_consistency', {'input': real_document})
                return response.structured_content

        fastmcp_result = asyncio.run(fastmcp())
        native_responses = run_client_session(str(folder), [
            ('tools/call', {'name': 'lunheng_check_numeric_consistency', 'arguments': {'input': {}}}),
            ('tools/call', {'name': 'lunheng_check_numeric_consistency', 'arguments': {'input': real_document}}),
        ])
        if not native_responses[0].get('isError'):
            raise ValueError('桌面 MCP 非法输入未被拒绝。')
        native_result = native_responses[1]['structuredContent']

    result = {
        'schema': 'lunheng.asset-verification.v1', 'verified_at_utc': datetime.now(timezone.utc).isoformat(),
        'consumer': 'fresh temporary directory; no desktop UI or model credential',
        'provider_calls': 0,
        'cli': {'defect_exit_code': 1, 'closed': 1, 'verified': True},
        'fastmcp': {'matches_direct': engine.digest(fastmcp_result) == engine.digest(expected),
                    'survives_invalid_input': True},
        'native_mcp': {'matches_direct': engine.digest(native_result) == engine.digest(expected),
                       'survives_invalid_input': True},
        'real_project': 'QASPER 2105.03011v1 with labeled synthetic AuditProbe',
        'boundary': '工程与传输一致性证据；不是自然缺陷检出率、科学质量或真实作者收益证据。',
    }
    if not all((result['fastmcp']['matches_direct'], result['native_mcp']['matches_direct'])):
        raise ValueError('MCP 与直接规则调用结果不一致。')
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('x', encoding='utf-8') as stream:
        stream.write(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', type=Path, required=True, help='个人仓库中 demo 目录的路径')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(verify(args.repo, args.output), ensure_ascii=False))
