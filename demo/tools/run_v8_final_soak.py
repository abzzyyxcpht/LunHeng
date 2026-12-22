# Copyright (c) 2026 LunHeng Team. Apache-2.0.
"""终版 30 分钟持续稳定性测试：真实服务子进程 + 多模拟评委并发真实 API 循环。"""
from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
from datetime import datetime, timezone
import json
from pathlib import Path
import socket
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any
from urllib.request import Request, urlopen

DEMO_ROOT = Path(__file__).resolve().parents[1]


GET_ENDPOINTS = (
    '/api/health',
    '/api/sample',
    '/api/projects',
    '/api/v8/quality/rules',
    '/api/v8/tickets',
)


def _process_stats(pid: int) -> dict[str, float | None]:
    if sys.platform != 'win32':
        return {'rss_mb': None, 'peak_rss_mb': None, 'handles': None}
    kernel32 = ctypes.windll.kernel32
    psapi = ctypes.windll.psapi

    class PMC(ctypes.Structure):
        _fields_ = [
            ('cb', wintypes.DWORD), ('PageFaultCount', wintypes.DWORD),
            ('PeakWorkingSetSize', ctypes.c_size_t), ('WorkingSetSize', ctypes.c_size_t),
            ('QuotaPeakPagedPoolUsage', ctypes.c_size_t), ('QuotaPagedPoolUsage', ctypes.c_size_t),
            ('QuotaPeakNonPagedPoolUsage', ctypes.c_size_t), ('QuotaNonPagedPoolUsage', ctypes.c_size_t),
            ('PagefileUsage', ctypes.c_size_t), ('PeakPagefileUsage', ctypes.c_size_t),
        ]

    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(PMC), wintypes.DWORD]
    psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
    kernel32.GetProcessHandleCount.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel32.GetProcessHandleCount.restype = wintypes.BOOL

    h = kernel32.OpenProcess(0x1000, False, pid)
    if not h:
        return {'rss_mb': None, 'peak_rss_mb': None, 'handles': None}
    try:
        pmc = PMC()
        pmc.cb = ctypes.sizeof(PMC)
        rss = peak = handles = None
        if psapi.GetProcessMemoryInfo(h, ctypes.byref(pmc), pmc.cb):
            rss = round(pmc.WorkingSetSize / (1024 * 1024), 2)
            peak = round(pmc.PeakWorkingSetSize / (1024 * 1024), 2)
        hcount = wintypes.DWORD(0)
        if kernel32.GetProcessHandleCount(h, ctypes.byref(hcount)):
            handles = int(hcount.value)
        return {'rss_mb': rss, 'peak_rss_mb': peak, 'handles': handles}
    finally:
        kernel32.CloseHandle(h)


def _http(method: str, url: str, body: dict | None = None, timeout: float = 30.0) -> tuple[int, bytes]:
    data = None
    headers = {'Accept': 'application/json'}
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode('utf-8')
        headers['Content-Type'] = 'application/json'
    req = Request(url, data=data, headers=headers, method=method)
    with urlopen(req, timeout=timeout) as resp:
        return int(resp.status), resp.read()


def run_soak(
    *,
    python_exe: Path,
    source_dir: Path,
    db_dir: Path,
    duration_s: float,
    engine: str = 'openjiuwen-workflow',
    workers: int = 4,
    interval_s: float = 0.08,
    pipeline_every: int = 32,
) -> dict[str, Any]:
    """启动隔离服务并在 duration_s 内由 workers 并发执行混合 API 负载。"""
    db_dir = Path(db_dir)
    db_dir.mkdir(parents=True, exist_ok=True)
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        port = s.getsockname()[1]
    base = f'http://127.0.0.1:{port}'
    log_path = db_dir / 'soak-server.log'
    cmd = [
        str(python_exe), '-B', '-X', 'utf8', '-m', 'prototype.server',
        '--host', '127.0.0.1', '--port', str(port), '--engine', engine,
        '--db-path', str(db_dir / 'soak_sessions.sqlite3'),
    ]
    import os
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', PYTHONIOENCODING='utf-8', PYTHONUTF8='1')
    proc = None
    started_iso = datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')
    logf = open(log_path, 'w', encoding='utf-8', errors='replace')
    try:
        proc = subprocess.Popen(cmd, cwd=str(source_dir), env=env, stdout=logf, stderr=subprocess.STDOUT)
        boot_t0 = time.perf_counter()
        boot_ok = False
        while time.perf_counter() - boot_t0 < 90.0:
            if proc.poll() is not None:
                break
            try:
                code, _ = _http('GET', base + '/api/health', timeout=2.0)
                if code == 200:
                    boot_ok = True
                    break
            except Exception:
                time.sleep(0.2)
        if not boot_ok:
            logf.flush()
            tail = log_path.read_text(encoding='utf-8', errors='replace')[-1500:] if log_path.is_file() else ''
            return {
                'passed': False, 'boot_ok': False, 'duration_s_requested': duration_s,
                'errors_count': 1, 'errors': [f'服务启动失败或超时: {tail}'],
            }

        boot_wall_s = round(time.perf_counter() - boot_t0, 3)
        prewarm_ready_wall_s = boot_wall_s
        if engine == 'openjiuwen-workflow':
            prewarm_deadline = time.perf_counter() + 240.0
            prewarm_ok = False
            while time.perf_counter() < prewarm_deadline:
                try:
                    st_h, raw_h = _http('GET', base + '/api/health', timeout=5.0)
                    if st_h == 200 and json.loads(raw_h.decode('utf-8')).get('workflow_prewarm_ready') is True:
                        prewarm_ok = True
                        break
                except Exception:
                    pass
                time.sleep(0.5)
            prewarm_ready_wall_s = round(time.perf_counter() - boot_t0, 3)
            if not prewarm_ok:
                return {
                    'schema': 'lunheng.v8-final-soak.v1',
                    'passed': False, 'boot_ok': True, 'prewarm_ready': False,
                    'prewarm_ready_wall_s': prewarm_ready_wall_s,
                    'duration_s_requested': duration_s, 'errors_count': 1, 'errors_total': 1,
                    'errors_sample': ['openJiuwen Workflow 后台预热 240s 内未完成'],
                }
        code, raw = _http('GET', base + '/api/sample', timeout=30.0)
        sample_doc = json.loads(raw.decode('utf-8'))
        p0 = _process_stats(proc.pid)

        stop_at = time.monotonic() + float(duration_s)
        lock = threading.Lock()
        latencies: dict[str, list[float]] = {}
        errors: list[str] = []
        error_events: list[dict[str, Any]] = []
        errors_total = 0
        pipeline_calls = 0
        pipeline_ok = 0
        requests_total = 0
        ok_200_total = 0
        rss_samples: list[float] = []
        handles_samples: list[int] = []

        def worker(wid: int):
            nonlocal requests_total, ok_200_total, errors_total, pipeline_calls, pipeline_ok
            n = 0
            while time.monotonic() < stop_at:
                is_pipe = pipeline_every > 0 and n >= 4 + wid * 8 and (n - wid * 8) % pipeline_every == 4
                if is_pipe:
                    method, path = 'POST', '/api/v8/workspace/pipeline'
                    body = {
                        'stage': 'analyze', 'project_id': f'judge_soak_w{wid}',
                        'manuscript_key': f'judge_soak_ms_{wid}_{n}', 'document': sample_doc,
                    }
                elif n % (len(GET_ENDPOINTS) + 1) == 0:
                    method, path, body = 'POST', '/api/review', sample_doc
                else:
                    method, path, body = 'GET', GET_ENDPOINTS[n % len(GET_ENDPOINTS)], None
                n += 1
                t0 = time.perf_counter()
                try:
                    st, raw_body = _http(method, base + path, body, timeout=90.0 if is_pipe else 45.0)
                    ms = (time.perf_counter() - t0) * 1000.0
                    pipe_success = True
                    if is_pipe and st == 200:
                        try:
                            pdata = json.loads(raw_body.decode('utf-8'))
                            pipe_success = bool((pdata.get('orchestration') or {}).get('engine'))
                        except Exception:
                            pipe_success = False
                    with lock:
                        requests_total += 1
                        if is_pipe:
                            pipeline_calls += 1
                            if st == 200 and pipe_success:
                                pipeline_ok += 1
                        if st != 200 or not pipe_success:
                            errors_total += 1
                            msg = f'{method} {path} HTTP {st}' + ('' if pipe_success else ' missing orchestration.engine')
                            if len(errors) < 50:
                                errors.append(msg)
                            if len(error_events) < 100:
                                error_events.append({'t_rel_s': round(time.monotonic() - t_start, 2), 'error': msg})
                        else:
                            ok_200_total += 1
                            latencies.setdefault(path, []).append(ms)
                except Exception as exc:
                    with lock:
                        requests_total += 1
                        errors_total += 1
                        if is_pipe:
                            pipeline_calls += 1
                        msg = f'{method} {path} {type(exc).__name__}: {str(exc)[:120]}'
                        if len(errors) < 50:
                            errors.append(msg)
                        if len(error_events) < 100:
                            error_events.append({'t_rel_s': round(time.monotonic() - t_start, 2), 'error': msg})
                time.sleep(interval_s)

        t_start = time.monotonic()
        threads = [threading.Thread(target=worker, args=(i,), daemon=True) for i in range(max(1, workers))]
        for t in threads:
            t.start()
        last_sample = time.monotonic()
        while any(t.is_alive() for t in threads):
            remaining = stop_at - time.monotonic()
            if remaining > 0:
                time.sleep(min(0.5, max(0.02, remaining)))
            now = time.monotonic()
            if now - last_sample >= 10.0 or now >= stop_at:
                st = _process_stats(proc.pid)
                if st['rss_mb'] is not None:
                    rss_samples.append(float(st['rss_mb']))
                if st['handles'] is not None:
                    handles_samples.append(int(st['handles']))
                last_sample = now
        loop_stop_wall = time.monotonic()
        duration_loop = round(min(float(duration_s), max(0.0, loop_stop_wall - t_start)), 2)
        for t in threads:
            t.join(timeout=95)
        duration_actual = round(time.monotonic() - t_start, 2)
        drain_wait = round(max(0.0, duration_actual - duration_loop), 2)
        p_end = _process_stats(proc.pid)
        proc.terminate()
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=10)
    finally:
        if proc is not None and proc.poll() is None:
            proc.kill()
        logf.close()

    time.sleep(0.5)
    port_released = False
    try:
        with socket.socket() as s:
            s.settimeout(1.0)
            port_released = s.connect_ex(('127.0.0.1', port)) != 0
    except OSError:
        port_released = True

    server_log_tail = ''
    server_error_lines: list[str] = []
    try:
        full_log = log_path.read_text(encoding='utf-8', errors='replace')
        server_log_tail = full_log[-12000:]
        for line in full_log.splitlines():
            if any(tok in line for tok in ('HTTP/1.1" 5', 'Traceback', '[lunheng-5', 'OperationalError', 'Error 5')):
                server_error_lines.append(line[:300])
        server_error_lines = server_error_lines[:60]
    except OSError:
        server_log_tail = ''
    all_lats = [v for vals in latencies.values() for v in vals]
    all_sorted = sorted(all_lats)
    p95 = round(all_sorted[int(len(all_sorted) * 0.95) - 1], 2) if all_sorted else None
    p50 = round(statistics.median(all_lats), 2) if all_lats else None
    passed = bool(boot_ok and duration_loop >= float(duration_s) - 0.1 and errors_total == 0 and port_released and (engine != 'openjiuwen-workflow' or pipeline_every <= 0 or pipeline_ok == pipeline_calls))
    return {
        'schema': 'lunheng.v8-final-soak.v1',
        'passed': passed,
        'boot_ok': True,
        'engine': engine,
        'started_at_utc': started_iso,
        'completed_at_utc': datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z'),
        'duration_s_requested': duration_s,
        'duration_actual_s': duration_actual,
        'duration_loop_s': duration_loop,
        'drain_wait_s': drain_wait,
        'boot_wall_s': boot_wall_s,
        'prewarm_ready_wall_s': prewarm_ready_wall_s,
        'workers': workers,
        'requests_total': requests_total,
        'requests_ok_200': ok_200_total,
        'errors_count': errors_total,
        'errors_total': errors_total,
        'errors_sample': errors[:50],
        'error_events': error_events,
        'server_log_tail': server_log_tail,
        'server_error_lines': server_error_lines,
        'v8_pipeline_calls': pipeline_calls,
        'v8_pipeline_ok': pipeline_ok,
        'latency_ms': {'p50': p50, 'p95': p95, 'max': round(max(all_lats), 2) if all_lats else None},
        'per_endpoint_avg_ms': {k: round(sum(v) / len(v), 2) for k, v in sorted(latencies.items()) if v},
        'memory_and_handles': {
            'rss_start_mb': p0.get('rss_mb'), 'rss_end_mb': p_end.get('rss_mb'),
            'rss_delta_mb': round((p_end.get('rss_mb') or 0) - (p0.get('rss_mb') or 0), 2) if p0.get('rss_mb') is not None else None,
            'rss_peak_sampled_mb': max(rss_samples) if rss_samples else None,
            'handles_start': p0.get('handles'), 'handles_end': p_end.get('handles'),
            'handles_peak_sampled': max(handles_samples) if handles_samples else None,
        },
        'port_released_after_stop': port_released,
    }


def build_arg_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--python-exe', type=Path, default=Path(sys.executable))
    parser.add_argument('--source-dir', type=Path, default=DEMO_ROOT)
    parser.add_argument('--duration-s', type=float, default=1815.0)
    parser.add_argument('--engine', default='openjiuwen-workflow', choices=('openjiuwen-workflow', 'offline-rules'))
    parser.add_argument('--workers', type=int, default=4)
    parser.add_argument('--pipeline-every', type=int, default=32)
    parser.add_argument('--output', type=Path, default=DEMO_ROOT / 'evidence' / 'final' / 'v8_final_soak_receipt.json')
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    (DEMO_ROOT / '.local').mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='lh-v8-soak-', dir=DEMO_ROOT / '.local') as td:
        rep = run_soak(
            python_exe=args.python_exe.resolve(), source_dir=args.source_dir.resolve(),
            db_dir=Path(td), duration_s=args.duration_s, engine=args.engine, workers=args.workers,
            pipeline_every=args.pipeline_every,
        )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({k: rep.get(k) for k in ('passed', 'engine', 'duration_actual_s', 'requests_total', 'errors_count', 'v8_pipeline_calls', 'latency_ms', 'port_released_after_stop')}, ensure_ascii=False, indent=2))
    return 0 if rep['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
