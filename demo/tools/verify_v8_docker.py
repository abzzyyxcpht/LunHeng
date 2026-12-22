# Copyright (c) 2026 LunHeng Team. Apache-2.0.
"""Docker 镜像真实构建与隔离容器端到端验收（测试后自动清理容器与卷，保留镜像）。"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import socket
import subprocess
import time
from typing import Any
from urllib.request import Request, urlopen

DEMO_ROOT = Path(__file__).resolve().parents[1]


def _docker(args: list[str], timeout: int = 1800, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(
        ['docker', *args], cwd=str(DEMO_ROOT), capture_output=True, text=True,
        encoding='utf-8', errors='replace', timeout=timeout, check=check,
    )


def _http(method: str, url: str, body: dict | None = None, timeout: float = 60.0) -> tuple[int, Any]:
    data = json.dumps(body, ensure_ascii=False).encode('utf-8') if body is not None else None
    headers = {'Host': '127.0.0.1:8770'}
    if data is not None:
        headers['Content-Type'] = 'application/json'
    req = Request(url, data=data, headers=headers, method=method)
    with urlopen(req, timeout=timeout) as r:
        raw = r.read().decode('utf-8', errors='replace')
        try:
            return r.status, json.loads(raw)
        except ValueError:
            return r.status, raw


def verify_docker() -> dict[str, Any]:
    t0 = time.perf_counter()
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        port = s.getsockname()[1]
    name = f'lunheng-v8-verify-{port}'
    vol = f'{name}_data'

    out: dict[str, Any] = {
        'schema': 'lunheng.v8-final-docker-verification.v1',
        'started_at_utc': datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z'),
        'test_container': name, 'test_volume': vol,
    }
    built_image = None
    try:
        import os as _os
        build_args = ['compose', 'build']
        pip_index = _os.environ.get('LUNHENG_DOCKER_PIP_INDEX', '').strip()
        if pip_index:
            build_args += ['--build-arg', f'PIP_INDEX_URL={pip_index}']
        cb = _docker(build_args, timeout=2400, check=False)
        out['compose_build_exit'] = cb.returncode
        out['compose_build_tail'] = ((cb.stdout or '') + (cb.stderr or ''))[-1800:]
        if cb.returncode != 0:
            out['passed'] = False
            return out
        imgs = _docker(['compose', 'config', '--images'], timeout=60, check=False).stdout.strip().splitlines()
        image_ref = next((x.strip() for x in imgs if x.strip()), None)
        if not image_ref:
            out['passed'] = False
            out['reason'] = '未从 docker compose config --images 取得镜像名'
            return out

        run_p = _docker([
            'run', '-d', '--name', name, '-p', f'127.0.0.1:{port}:8770',
            '-v', f'{vol}:/app/.local',
            '-e', 'LUNHENG_WORKSWARM_PYTHON=/opt/workswarm-venv/bin/python',
            image_ref,
        ], timeout=120, check=False)
        out['docker_run_exit'] = run_p.returncode
        if run_p.returncode != 0:
            out['passed'] = False
            out['run_stderr'] = (run_p.stderr or '')[-1000:]
            return out

        base = f'http://127.0.0.1:{port}'
        health = None
        boot_t0 = time.perf_counter()
        while time.perf_counter() - boot_t0 < 120:
            try:
                st, body = _http('GET', base + '/api/health', timeout=3)
                if st == 200:
                    health = body
                    break
            except Exception:
                time.sleep(1.0)
        out['health_ok'] = health is not None and health.get('ok') is True
        out['health_mode'] = health.get('mode') if health else None
        if health is None:
            logs = _docker(['logs', name], timeout=30, check=False)
            out['container_logs_tail'] = ((logs.stdout or '') + (logs.stderr or ''))[-2000:]
            out['passed'] = False
            return out

        st, html = _http('GET', base + '/', timeout=20)
        out['root_html_ok'] = st == 200 and 'workspace-v3-tab' in str(html)
        st, sample = _http('GET', base + '/api/sample', timeout=30)
        st, rev = _http('POST', base + '/api/review', sample, timeout=90)
        out['review_workflow_ok'] = st == 200 and isinstance(rev, dict) and rev.get('mode') == 'openjiuwen-workflow'

        pipe_body = {'stage': 'analyze', 'project_id': 'docker_verify_proj', 'manuscript_key': 'docker_doc', 'document': sample}
        st, pipe = _http('POST', base + '/api/v8/workspace/pipeline', pipe_body, timeout=120)
        out['pipeline_workflow_ok'] = st == 200 and (pipe.get('orchestration') or {}).get('engine') == 'openjiuwen-workflow'

        st, b4 = _http('GET', base + '/api/v8/benchmarks/v4', timeout=30)
        out['benchmark_v4_bundled_ok'] = (
            st == 200 and isinstance(b4, dict) and b4.get('benchmark_v4_available') is True
            and (b4.get('benchmark_v4_receipt', {}).get('v4_combined_all', {}).get('passed_cases') == 48)
        )

        ws_p = _docker([
            'exec', '-w', '/app', name, '/opt/lunheng-venv/bin/python', '-B', '-X', 'utf8', '-c',
            "import os,json; from prototype.jiuwen_swarm import runtime_status; print('WS='+json.dumps(runtime_status(python_executable=os.environ.get('LUNHENG_WORKSWARM_PYTHON'))))",
        ], timeout=180, check=False)
        out['workswarm_available_in_container'] = False
        for line in (ws_p.stdout or '').splitlines():
            if line.startswith('WS='):
                out['workswarm_available_in_container'] = json.loads(line[3:]).get('available') is True
        out['workswarm_exec_stderr_tail'] = (ws_p.stderr or '')[-500:]

        mcp_p = _docker([
            'exec', '-w', '/app', name, '/opt/lunheng-venv/bin/python', '-B', '-X', 'utf8',
            'tools/serve_mcp.py', '--check', '--json',
        ], timeout=90, check=False)
        out['mcp_tool_count_in_container'] = None
        if mcp_p.returncode == 0:
            try:
                out['mcp_tool_count_in_container'] = json.loads(mcp_p.stdout).get('tool_count')
            except Exception:
                pass
        out['mcp_check_ok'] = out['mcp_tool_count_in_container'] == 6

        ls_before = _docker(['exec', name, 'sh', '-c', 'ls /app/.local/*.sqlite3 2>/dev/null | wc -l'], check=False).stdout.strip()
        st, created_proj = _http('POST', base + '/api/projects', {'name': 'docker-persist-probe', 'venue_target': 'ACL'}, timeout=30)
        probe_id = (created_proj.get('project') or {}).get('id') if st == 200 and isinstance(created_proj, dict) else None
        out['persist_probe_project_id'] = probe_id
        _docker(['restart', name], timeout=120)
        reboot_ok = False
        r_t0 = time.perf_counter()
        while time.perf_counter() - r_t0 < 90:
            try:
                st, _ = _http('GET', base + '/api/health', timeout=3)
                if st == 200:
                    reboot_ok = True
                    break
            except Exception:
                time.sleep(1.0)
        ls_after = _docker(['exec', name, 'sh', '-c', 'ls /app/.local/*.sqlite3 2>/dev/null | wc -l'], check=False).stdout.strip()
        probe_found = False
        if probe_id and reboot_ok:
            st_p, snap = _http('GET', base + '/api/projects', timeout=20)
            probe_found = st_p == 200 and probe_id in json.dumps(snap, ensure_ascii=False)
        out['restart_probe_found_via_api'] = probe_found
        out['restart_persistence_ok'] = (
            reboot_ok and probe_found and ls_before.isdigit() and int(ls_before) >= 3 and ls_before == ls_after
        )

        out['passed'] = all([
            out.get('compose_build_exit') == 0,
            out['health_ok'] and out['health_mode'] == 'openjiuwen-workflow', out['root_html_ok'],
            out['review_workflow_ok'], out['pipeline_workflow_ok'], out['benchmark_v4_bundled_ok'],
            out['workswarm_available_in_container'], out['mcp_check_ok'], out['restart_persistence_ok'],
        ])
        return out
    finally:
        _docker(['rm', '-f', name], timeout=60, check=False)
        _docker(['volume', 'rm', vol], timeout=60, check=False)
        out['cleaned_test_container_and_volume'] = True
        if out.get('passed'):
            out['completed_at_utc'] = datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=DEMO_ROOT / 'evidence' / 'final' / 'v8_final_docker_verification.json')
    args = parser.parse_args()
    rep = verify_docker()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({k: v for k, v in rep.items() if 'tail' not in k and 'logs' not in k}, ensure_ascii=False, indent=2))
    return 0 if rep.get('passed') else 1


if __name__ == '__main__':
    raise SystemExit(main())
