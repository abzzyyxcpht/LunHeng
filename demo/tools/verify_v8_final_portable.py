# Copyright (c) 2026 LunHeng Team. Apache-2.0.
"""在全新解压的正式便携包（中文与空格路径）上实测 3 个 P2 修复与核心主链路。"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from typing import Any
import urllib.request
import zipfile

DEMO_ROOT = Path(__file__).resolve().parents[1]


def evaluate_portable_results(r: dict[str, Any]) -> dict[str, Any]:
    """纯函数评估探针结果，任一关键项不满足即不通过。"""
    checks = {
        'mcp_module_import_and_6_tools': bool(r.get('mcp_module_import_ok')) and r.get('mcp_tool_count') == 6,
        'mcp_server_builds': bool(r.get('mcp_build_server_ok')),
        'mcp_cli_selfcheck_runs': bool(r.get('mcp_cli_check_ok')),
        'mcp_real_stdio_call_ok': bool(r.get('mcp_stdio_call_ok')),
        'model_resilience_fast_and_bundled': (
            float(r.get('model_resilience_get_s', 999)) < 5.0
            and bool(r.get('model_resilience_receipt_available'))
            and not r.get('model_resilience_heavy_rail_loaded')
        ),
        'workswarm_available_and_flow_runs': bool(r.get('workswarm_runtime_available')) and bool(r.get('workswarm_flow_verified')),
        'http_server_default_command_and_workflow': (
            bool(r.get('http_health_ok')) and r.get('http_health_mode') == 'openjiuwen-workflow'
            and bool(r.get('http_root_html_ok')) and bool(r.get('http_review_workflow_ok'))
            and bool(r.get('http_pipeline_workflow_ok'))
        ),
        'program_dir_zero_sqlite_writes': r.get('program_dir_sqlite_count_after') == 0 and r.get('program_dir_sqlite_unchanged') is True,
        'port_released_after_stop': bool(r.get('port_released_after_stop')),
    }
    return {'passed': all(checks.values()), 'checks': checks}


def _run_py(py: Path, cwd: Path, code: str, timeout: float = 120.0, env_extra: dict | None = None) -> subprocess.CompletedProcess:
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', PYTHONIOENCODING='utf-8')
    env.pop('PYTHONPATH', None)
    if env_extra:
        env.update(env_extra)
    return subprocess.run(
        [str(py), '-B', '-X', 'utf8', '-c', code], cwd=str(cwd), env=env,
        capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=timeout,
    )


def _robust_rmtree(path: Path, attempts: int = 6) -> bool:
    import time as _t
    path = Path(path)
    for i in range(attempts):
        if not path.exists():
            return True
        try:
            shutil.rmtree(path)
        except Exception:
            pass
        _t.sleep(1.5)
    return not path.exists()


def _sqlite_snapshot(root: Path) -> dict[str, tuple[int, int]]:
    snap = {}
    for p in root.rglob('*'):
        if p.is_file() and '.sqlite' in p.name:
            st = p.stat()
            snap[p.relative_to(root).as_posix()] = (st.st_size, st.st_mtime_ns)
    return snap


def verify_portable_zip(zip_path: Path, extract_root: Path, *, keep_extracted: bool = False) -> dict[str, Any]:
    import subprocess as _sp
    zip_path = Path(zip_path).resolve()
    extract_root = Path(extract_root)
    r: dict[str, Any] = {'zip_path': str(zip_path), 'extract_dir': str(extract_root)}
    (DEMO_ROOT / '.local').mkdir(exist_ok=True)
    work_tmp = Path(tempfile.mkdtemp(prefix='lh-portable-probes-', dir=DEMO_ROOT / '.local'))
    try:
        if extract_root.exists():
            _robust_rmtree(extract_root)
        extract_root.mkdir(parents=True)
        t_extract = time.perf_counter()
        with zipfile.ZipFile(zip_path) as z:
            z.extractall(extract_root)
        r['extract_s'] = round(time.perf_counter() - t_extract, 2)
        snap_before = _sqlite_snapshot(extract_root)

        py = extract_root / 'runtime' / 'python.exe'
        src = extract_root / 'source'
        r['mcp_stdio_call_ok'] = False

        # 1. MCP import, build_server actual list_tools count and CLI self-check
        mcp_code = (
            "import json, asyncio; from prototype import mcp_service as m; "
            "s = m.build_server(); tools = asyncio.run(s.list_tools()); "
            "print('MCPRES=' + json.dumps({'import_ok': True, 'backend': m.MCP_BACKEND, 'count': len(tools), 'server': bool(s)}))"
        )
        p = _run_py(py, src, mcp_code, timeout=90)
        r['mcp_module_import_ok'] = p.returncode == 0
        r['mcp_stderr_tail'] = (p.stderr or '')[-600:]
        if 'MCPRES=' in (p.stdout or ''):
            line = [ln for ln in p.stdout.splitlines() if ln.startswith('MCPRES=')][-1]
            info = json.loads(line[len('MCPRES='):])
            r['mcp_tool_count'] = info['count']
            r['mcp_build_server_ok'] = info['server']
            r['mcp_backend'] = info['backend']
        else:
            r['mcp_tool_count'] = 0
            r['mcp_build_server_ok'] = False

        pm = _sp.run(
            [str(py), '-B', str(src / 'tools' / 'serve_mcp.py'), '--check', '--json'],
            cwd=str(work_tmp), capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=90,
        )
        r['mcp_cli_check_ok'] = False
        if pm.returncode == 0:
            try:
                r['mcp_cli_check_ok'] = json.loads(pm.stdout).get('tool_count') == 6
            except Exception:
                pass
        r['mcp_cli_stderr_tail'] = (pm.stderr or '')[-400:]

        # 2. Model resilience GET latency, bundled receipt, no heavy rail import
        mr_code = (
            "import time, json, sys; from prototype.v8_api_bridge import handle_v8_model_resilience_get; "
            "t=time.perf_counter(); res=handle_v8_model_resilience_get(); "
            "print('MRRES=' + json.dumps({'s': round(time.perf_counter()-t, 3), 'receipt': bool(res.get('receipt_available')), 'rail': 'prototype.jiuwen_rails' in sys.modules}))"
        )
        pmr = _run_py(py, src, mr_code, timeout=60)
        if 'MRRES=' in (pmr.stdout or ''):
            mi = json.loads([ln for ln in pmr.stdout.splitlines() if ln.startswith('MRRES=')][-1][len('MRRES='):])
            r['model_resilience_get_s'] = mi['s']
            r['model_resilience_receipt_available'] = mi['receipt']
            r['model_resilience_heavy_rail_loaded'] = mi['rail']
        else:
            r.update({'model_resilience_get_s': 999.0, 'model_resilience_receipt_available': False, 'model_resilience_heavy_rail_loaded': True})

        # 3. WorkSwarm status + real SwarmFlow human gate start/resume in isolated storage
        ws_db = work_tmp / 'ws-storage'
        ws_code = (
            "import json; from prototype import jiuwen_swarm as js; from prototype.engine import sample_input; "
            f"py = r'{py}'; st = js.runtime_status(python_executable=py, refresh=True); "
            f"runner = js.WorkSwarmRunner(storage_root=r'{ws_db}', python_executable=py); "
            "doc = sample_input(); first = runner.start(doc); "
            "pend = first.get('pending') or {}; "
            "second = runner.resume(first['run_id'], pend.get('correlation_id'), response='作者已核对样本与表格，提交复核。') if pend.get('correlation_id') else {}; "
            "print('WSRES=' + json.dumps({'available': bool(st.get('available')), 's_first': first.get('status'), 's_second': second.get('status'), 'reason': st.get('reason')}))"
        )
        pws = _run_py(py, src, ws_code, timeout=300, env_extra={'LUNHENG_WORKSWARM_PYTHON': str(py)})
        r['workswarm_probe_stderr'] = (pws.stderr or '')[-500:]
        if 'WSRES=' in (pws.stdout or ''):
            wi = json.loads([ln for ln in pws.stdout.splitlines() if ln.startswith('WSRES=')][-1][len('WSRES='):])
            r['workswarm_runtime_available'] = wi['available']
            r['workswarm_flow_verified'] = (wi['s_first'] == 'awaiting_author' and wi['s_second'] == 'completed')
        else:
            r['workswarm_runtime_available'] = False
            r['workswarm_flow_verified'] = False

        # 4. Exact documented server command via runtime/python.exe -m prototype.server
        with socket.socket() as s:
            s.bind(('127.0.0.1', 0))
            port = s.getsockname()[1]
        base = f'http://127.0.0.1:{port}'
        srv_log = open(work_tmp / 'server.log', 'w', encoding='utf-8', errors='replace')
        srv = subprocess.Popen(
            [str(py), '-B', '-m', 'prototype.server', '--host', '127.0.0.1', '--port', str(port),
             '--engine', 'openjiuwen-workflow', '--db-path', str(work_tmp / 'sessions.sqlite3')],
            cwd=str(src), stdout=srv_log, stderr=subprocess.STDOUT,
        )
        try:
            health = None
            t0 = time.perf_counter()
            while time.perf_counter() - t0 < 90:
                if srv.poll() is not None:
                    break
                try:
                    with urllib.request.urlopen(base + '/api/health', timeout=3) as resp:
                        if resp.status == 200:
                            health = json.loads(resp.read().decode('utf-8'))
                            break
                except Exception:
                    time.sleep(0.3)
            r['http_health_ok'] = health is not None and health.get('ok') is True
            r['http_health_mode'] = health.get('mode') if health else None
            r['http_root_html_ok'] = False
            r['http_review_workflow_ok'] = False
            r['http_pipeline_workflow_ok'] = False
            if health is not None:
                with urllib.request.urlopen(base + '/', timeout=15) as resp:
                    r['http_root_html_ok'] = resp.status == 200 and b'workspace-v3-tab' in resp.read()
                with urllib.request.urlopen(base + '/api/sample', timeout=30) as resp:
                    doc = json.loads(resp.read().decode('utf-8'))
                req = urllib.request.Request(
                    base + '/api/review', data=json.dumps(doc, ensure_ascii=False).encode('utf-8'),
                    headers={'Content-Type': 'application/json'}, method='POST',
                )
                with urllib.request.urlopen(req, timeout=60) as resp:
                    rev = json.loads(resp.read().decode('utf-8'))
                    r['http_review_workflow_ok'] = rev.get('mode') == 'openjiuwen-workflow'

                # Real MCP stdio roundtrip using portable interpreter WITHOUT -X utf8
                rpcs = [
                    {'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {'protocolVersion': '2024-11-05'}},
                    {'jsonrpc': '2.0', 'method': 'notifications/initialized', 'params': {}},
                    {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list', 'params': {}},
                    {'jsonrpc': '2.0', 'id': 3, 'method': 'tools/call', 'params': {'name': 'lunheng_check_statistics', 'arguments': {'input': doc}}},
                ]
                mcp_wire = _sp.run(
                    [str(py), '-B', str(src / 'tools' / 'serve_mcp.py')],
                    input='\n'.join(json.dumps(x, ensure_ascii=False) for x in rpcs).encode('utf-8') + b'\n',
                    cwd=str(work_tmp), capture_output=True, timeout=60,
                )
                if mcp_wire.returncode == 0:
                    try:
                        mreps = [json.loads(x) for x in mcp_wire.stdout.decode('utf-8').splitlines() if x.strip()]
                        byid = {x.get('id'): x for x in mreps if x.get('id') is not None}
                        r['mcp_stdio_call_ok'] = (
                            len(byid.get(2, {}).get('result', {}).get('tools', [])) == 6
                            and byid.get(3, {}).get('result', {}).get('isError') is False
                            and isinstance(byid.get(3, {}).get('result', {}).get('structuredContent'), dict)
                        )
                    except Exception as exc:
                        r['mcp_stdio_call_error'] = type(exc).__name__

                pipe_body = {'stage': 'analyze', 'project_id': 'portable_verify_proj', 'manuscript_key': 'portable_doc', 'document': doc}
                preq = urllib.request.Request(
                    base + '/api/v8/workspace/pipeline', data=json.dumps(pipe_body, ensure_ascii=False).encode('utf-8'),
                    headers={'Content-Type': 'application/json'}, method='POST',
                )
                with urllib.request.urlopen(preq, timeout=90) as resp:
                    pres = json.loads(resp.read().decode('utf-8'))
                    r['http_pipeline_workflow_ok'] = (pres.get('orchestration') or {}).get('engine') == 'openjiuwen-workflow'
                    r['http_pipeline_session_id'] = (pres.get('orchestration') or {}).get('session_id')
                    r['http_pipeline_elapsed_ms'] = pres.get('elapsed_ms')
        finally:
            srv.terminate()
            try:
                srv.wait(timeout=15)
            except subprocess.TimeoutExpired:
                srv.kill()
                srv.wait(timeout=10)
            srv_log.close()

        time.sleep(0.8)
        with socket.socket() as s:
            s.settimeout(1.0)
            r['port_released_after_stop'] = s.connect_ex(('127.0.0.1', port)) != 0
        r['program_dir_sqlite_count_after'] = sum(1 for p in extract_root.rglob('*.sqlite3') if p.is_file())
        r['program_dir_sqlite_unchanged'] = (_sqlite_snapshot(extract_root) == snap_before)

        r['evaluation'] = evaluate_portable_results(r)
        r['passed'] = r['evaluation']['passed']
    finally:
        _robust_rmtree(work_tmp)
        if not keep_extracted:
            r['extract_cleanup_ok'] = _robust_rmtree(extract_root)
    return r


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('zip_path', type=Path)
    parser.add_argument('--extract-root', type=Path, default=Path(__file__).resolve().parents[1] / '.local' / 'portable-verify-extract')
    parser.add_argument('--keep-extracted', action='store_true')
    parser.add_argument('--output', type=Path, default=Path(__file__).resolve().parents[1] / 'evidence' / 'final' / 'v8_final_portable_verification.json')
    args = parser.parse_args(argv)
    rep = verify_portable_zip(args.zip_path, args.extract_root, keep_extracted=args.keep_extracted)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'passed': rep.get('passed'), 'evaluation': rep.get('evaluation'), 'mcp_backend': rep.get('mcp_backend'), 'model_resilience_get_s': rep.get('model_resilience_get_s'), 'workswarm_available': rep.get('workswarm_runtime_available'), 'workswarm_flow_verified': rep.get('workswarm_flow_verified'), 'pipeline_elapsed_ms': rep.get('http_pipeline_elapsed_ms')}, ensure_ascii=False, indent=2))
    return 0 if rep.get('passed') else 1


if __name__ == '__main__':
    raise SystemExit(main())
