# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Authentic >=30-minute integrated Flagship V7 stability, isolation, multimodal,
cross-paper, deep quality, agent recovery & resource soak harness.

Exercises a real live V7 ThreadingHTTPServer (SQLite WAL, multi-project isolation,
V7 Multimodal Figure Analysis + SVG security, V7 Cross-Paper Full-Text Evidence,
V7 Deep Quality Audit, V7 Project Knowledge Space + author-only 403 gate,
V7 Fixed Agent Dynamic Replanner + HITL + Fault Injection 0-recompute WAL recovery,
V7 12-Invariant Security Audit + Prompt Injection + Anti-SSRF, Periodic Core/Multimodal/
Cross-Paper Benchmarks, and freshly rebuilt V7 LunHeng-Portable subprocess probes)
for >=1810 seconds with genuine timestamps, 64-bit Win32 RSS/Handle/CPU & DB-size telemetry.
"""
from __future__ import annotations

import argparse
import base64
import ctypes
from ctypes import wintypes
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile
from threading import Thread
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

DEMO_ROOT = Path(__file__).resolve().parents[1]
if str(DEMO_ROOT) not in sys.path:
    sys.path.insert(0, str(DEMO_ROOT))

from prototype.server import create_server


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _http_json(base_url: str, method: str, path: str, payload: dict | None = None, timeout: int = 60) -> tuple[int, dict, float]:
    t0 = time.perf_counter()
    data = json.dumps(payload, ensure_ascii=False).encode('utf-8') if payload is not None else None
    headers = {'Content-Type': 'application/json'} if data is not None else {}
    req = Request(f'{base_url}{path}', data=data, headers=headers, method=method)
    try:
        with urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read().decode('utf-8'))
            return resp.status, body, (time.perf_counter() - t0) * 1000.0
    except HTTPError as err:
        raw = err.read().decode('utf-8', errors='replace')
        try:
            parsed = json.loads(raw)
        except Exception:
            parsed = {'raw': raw[:200]}
        return err.code, parsed, (time.perf_counter() - t0) * 1000.0


def _sample_process_metrics(db_dir: Path | None = None) -> dict:
    metrics: dict = {
        'timestamp_utc': _utc_now(),
        'pid': os.getpid(),
        'rss_mb': None,
        'peak_rss_mb': None,
        'handle_count': None,
        'cpu_seconds': round(time.process_time(), 3),
        'db_total_kb': None,
    }
    if db_dir and db_dir.is_dir():
        total_b = sum(p.stat().st_size for p in db_dir.glob('*.sqlite3*') if p.is_file())
        metrics['db_total_kb'] = round(total_b / 1024.0, 2)
    if sys.platform == 'win32':
        try:
            class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
                _fields_ = [
                    ('cb', wintypes.DWORD),
                    ('PageFaultCount', wintypes.DWORD),
                    ('PeakWorkingSetSize', ctypes.c_size_t),
                    ('WorkingSetSize', ctypes.c_size_t),
                    ('QuotaPeakPagedPoolUsage', ctypes.c_size_t),
                    ('QuotaPagedPoolUsage', ctypes.c_size_t),
                    ('QuotaPeakNonPagedPoolUsage', ctypes.c_size_t),
                    ('QuotaNonPagedPoolUsage', ctypes.c_size_t),
                    ('PagefileUsage', ctypes.c_size_t),
                    ('PeakPagefileUsage', ctypes.c_size_t),
                ]
            k32 = ctypes.WinDLL('kernel32', use_last_error=True)
            psapi = ctypes.WinDLL('psapi', use_last_error=True)
            k32.GetCurrentProcess.restype = wintypes.HANDLE
            psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESS_MEMORY_COUNTERS), wintypes.DWORD]
            psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
            k32.GetProcessHandleCount.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
            k32.GetProcessHandleCount.restype = wintypes.BOOL
            hproc = k32.GetCurrentProcess()
            pmc = PROCESS_MEMORY_COUNTERS()
            pmc.cb = ctypes.sizeof(pmc)
            if psapi.GetProcessMemoryInfo(hproc, ctypes.byref(pmc), pmc.cb):
                metrics['rss_mb'] = round(pmc.WorkingSetSize / (1024 * 1024), 2)
                metrics['peak_rss_mb'] = round(pmc.PeakWorkingSetSize / (1024 * 1024), 2)
            hc = wintypes.DWORD(0)
            if k32.GetProcessHandleCount(hproc, ctypes.byref(hc)):
                metrics['handle_count'] = int(hc.value)
        except Exception:
            pass
    return metrics


def _probe_portable_subprocess(workspace_root: Path) -> dict:
    portable_py = workspace_root / 'LunHeng-Portable' / 'runtime' / 'python.exe'
    portable_src = workspace_root / 'LunHeng-Portable' / 'source'
    if not portable_py.is_file() or not portable_src.is_dir():
        return {'available': False, 'ok': False, 'reason': 'LunHeng-Portable runtime not found'}
    t0 = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix='lh-v7-portable-soak-') as prof:
        proc = subprocess.Popen(
            [str(portable_py), '-B', '-X', 'utf8', '-m', 'prototype.desktop_web', prof],
            cwd=str(portable_src),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
        )
        health_ok = False
        v7_tools_ok = False
        v7_sec_ok = False
        try:
            port_line = proc.stdout.readline(32).strip() if proc.stdout else b''
            if port_line.isdigit():
                base = f'http://127.0.0.1:{int(port_line)}'
                st, h, _ = _http_json(base, 'GET', '/api/health', timeout=15)
                health_ok = (st == 200 and bool(h.get('ok')))
                st2, t, _ = _http_json(base, 'GET', '/api/v7/tools', timeout=15)
                v7_tools_ok = (st2 == 200 and len(t.get('tools') or []) == 16)
                st3, s, _ = _http_json(base, 'GET', '/api/v7/security/audit', timeout=25)
                v7_sec_ok = (st3 == 200 and s.get('passed_checks') == 12)
        finally:
            if proc.stdin:
                try:
                    proc.stdin.close()
                except OSError:
                    pass
            try:
                proc.wait(timeout=12)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
        clean_exit = (proc.returncode == 0)
        return {
            'available': True,
            'ok': bool(health_ok and v7_tools_ok and v7_sec_ok and clean_exit),
            'health_ok': health_ok,
            'v7_tools_ok': v7_tools_ok,
            'v7_security_ok': v7_sec_ok,
            'clean_exit': clean_exit,
            'exit_code': proc.returncode,
            'elapsed_ms': round((time.perf_counter() - t0) * 1000.0, 1),
        }


def _check(cond: bool, step: str, st: int, body: object) -> None:
    if not cond:
        snippet = json.dumps(body, ensure_ascii=False)[:240]
        raise AssertionError(f'{step}: status={st} body={snippet}')


def run_soak(duration_seconds: int, output_path: Path, pace_seconds: float = 1.5, max_cycles: int = 0) -> dict:
    workspace_root = DEMO_ROOT.parent
    started_at = _utc_now()
    t_start = time.monotonic()
    deadline = t_start + duration_seconds

    output_path.parent.mkdir(parents=True, exist_ok=True)
    soak_tmp_base = DEMO_ROOT / '.local' / '.soak-v7-work'
    soak_tmp_base.mkdir(parents=True, exist_ok=True)
    errors: list[dict] = []
    latencies_ms: list[float] = []
    resource_samples: list[dict] = [_sample_process_metrics()]
    portable_checks: list[dict] = []
    scenario_counts: dict[str, int] = {
        'project_switches': 0,
        'isolation_assertions': 0,
        'v7_knowledge_memory_403_gates': 0,
        'v7_multimodal_qasper_runs': 0,
        'v7_multimodal_svg_runs': 0,
        'v7_cross_paper_runs': 0,
        'v7_deep_quality_runs': 0,
        'evidence_intel_runs': 0,
        'agent_dynamic_replan_hitl': 0,
        'agent_fault_recovery_runs': 0,
        'agent_cancel_runs': 0,
        'controlled_error_injections': 0,
        'v7_security_audits': 0,
        'benchmark_slices': 0,
        'portable_lifecycle_probes': 0,
    }
    cycles = 0
    post_warmup_rss_mb = None
    post_warmup_handles = None

    svg_bar_b64 = base64.b64encode((DEMO_ROOT / 'prototype' / 'data' / 'v7_figures' / 'fig_vector_bar_chart.svg').read_bytes()).decode('ascii')
    svg_bad_b64 = base64.b64encode((DEMO_ROOT / 'prototype' / 'data' / 'v7_figures' / 'fig_malicious_security.svg').read_bytes()).decode('ascii')

    with tempfile.TemporaryDirectory(prefix='lunheng-v7-soak-', dir=str(soak_tmp_base)) as tmp_dir:
        tmp_path = Path(tmp_dir)
        db_path = tmp_path / 'sessions.sqlite3'
        server = create_server(0, 'offline-rules', host='127.0.0.1', db_path=db_path)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base_url = f'http://127.0.0.1:{server.server_port}'

        try:
            st, pa, _ = _http_json(base_url, 'POST', '/api/projects', {'name': 'V7 Soak Alpha', 'venue_target': 'ACL'})
            _check(st == 200, 'seed_project_a', st, pa)
            pid_a = pa['project']['id']
            st, pb, _ = _http_json(base_url, 'POST', '/api/projects', {'name': 'V7 Soak Beta', 'venue_target': 'Nature'})
            _check(st == 200, 'seed_project_b', st, pb)
            pid_b = pb['project']['id']

            fixtures = {}
            for fid in ('qasper_mutated', 'qasper_repaired', 'casimir_original'):
                st, loaded, ms = _http_json(base_url, 'POST', '/api/load-fixture', {'fixture_id': fid})
                _check(st == 200, f'load_fixture:{fid}', st, loaded)
                fixtures[fid] = loaded['document']
                latencies_ms.append(ms)

            # Warmup sample after openjiuwen + fixture seed
            warmup_sample = _sample_process_metrics(tmp_path)
            resource_samples.append(warmup_sample)
            post_warmup_rss_mb = warmup_sample.get('rss_mb')
            post_warmup_handles = warmup_sample.get('handle_count')

            p0 = _probe_portable_subprocess(workspace_root)
            portable_checks.append({'stage': 'start', **p0})
            scenario_counts['portable_lifecycle_probes'] += 1
            if not p0.get('ok'):
                errors.append({'cycle': 0, 'step': 'portable_start_probe', 'detail': p0})

            fixture_order = ('qasper_mutated', 'casimir_original', 'qasper_repaired')
            last_sample_t = t_start
            last_checkpoint_t = t_start

            while time.monotonic() < deadline and (max_cycles <= 0 or cycles < max_cycles):
                cycles += 1
                fid = fixture_order[cycles % len(fixture_order)]
                doc = fixtures[fid]
                active_pid = pid_a if cycles % 2 == 1 else pid_b
                other_pid = pid_b if active_pid == pid_a else pid_a

                try:
                    # 1. Project Space Isolation + Author-only confirmed_fact 403 Gate + Zero-Leak
                    st, sp, ms = _http_json(base_url, 'GET', f'/api/v7/project-space?project_id={active_pid}')
                    latencies_ms.append(ms)
                    _check(st == 200 and sp.get('project_id') == active_pid, 'v7_project_space', st, sp)
                    scenario_counts['project_switches'] += 1

                    st, denied, ms = _http_json(base_url, 'POST', '/api/v7/project-space/memory', {
                        'project_id': active_pid, 'memory_type': 'confirmed_fact', 'actor': 'agent',
                        'title': 'Blocked agent fact', 'content': f'cycle {cycles}',
                    })
                    latencies_ms.append(ms)
                    _check(st == 403, 'v7_author_only_403', st, denied)
                    scenario_counts['v7_knowledge_memory_403_gates'] += 1

                    st, mem, ms = _http_json(base_url, 'POST', '/api/v7/project-space/memory', {
                        'project_id': active_pid, 'memory_type': 'confirmed_fact', 'actor': 'author',
                        'title': f'Author Fact C{cycles}', 'content': f'Verified marker {cycles}-{active_pid}',
                        'source_locator': 'P1',
                    })
                    latencies_ms.append(ms)
                    _check(st == 200, 'v7_author_memory_create', st, mem)
                    mem_id = mem['memory']['memory_id']

                    st, sp_other, ms = _http_json(base_url, 'GET', f'/api/v7/project-space?project_id={other_pid}')
                    latencies_ms.append(ms)
                    _check(st == 200 and not any(m.get('memory_id') == mem_id for m in sp_other.get('memories') or []), 'v7_memory_isolation', st, sp_other)
                    scenario_counts['isolation_assertions'] += 1

                    st, xdel, ms = _http_json(base_url, 'DELETE', f'/api/v7/project-space/memory?project_id={other_pid}&memory_id={mem_id}')
                    latencies_ms.append(ms)
                    _check(st == 404, 'v7_cross_project_mem_delete_404', st, xdel)
                    scenario_counts['controlled_error_injections'] += 1

                    st, okdel, ms = _http_json(base_url, 'DELETE', f'/api/v7/project-space/memory?project_id={active_pid}&memory_id={mem_id}')
                    latencies_ms.append(ms)
                    _check(st == 200, 'v7_owner_mem_delete', st, okdel)

                    # 2. V7 Multimodal Figure Analysis (Real QASPER archive + Vector SVG + Malicious SVG Blocked)
                    st, qfigs, ms = _http_json(base_url, 'POST', '/api/v7/figures/analyze', {
                        'document': fixtures['qasper_mutated'], 'fixture_id': 'qasper_mutated',
                    })
                    latencies_ms.append(ms)
                    _check(st == 200 and len(qfigs.get('figures') or []) >= 2, 'v7_qasper_figures', st, qfigs)
                    scenario_counts['v7_multimodal_qasper_runs'] += 1

                    if cycles % 2 == 1:
                        st, svg_ok, ms = _http_json(base_url, 'POST', '/api/v7/figures/analyze', {
                            'image_base64': svg_bar_b64, 'filename': 'fig_vector_bar_chart.svg',
                        })
                        latencies_ms.append(ms)
                        _check(st == 200 and svg_ok['figures'][0]['chart_type'] == 'bar_chart', 'v7_svg_bar', st, svg_ok)
                        st, svg_bad, ms = _http_json(base_url, 'POST', '/api/v7/figures/analyze', {
                            'image_base64': svg_bad_b64, 'filename': 'fig_malicious_security.svg',
                        })
                        latencies_ms.append(ms)
                        _check(st == 200 and bool((svg_bad['figures'][0].get('security_flags') or {}).get('svg_unsafe_blocked')), 'v7_malicious_svg_blocked', st, svg_bad)
                        scenario_counts['v7_multimodal_svg_runs'] += 1

                    # 3. V7 Cross-Paper Evidence Verification + V7 Deep Quality + V6 Evidence Intel
                    st, cp, ms = _http_json(base_url, 'POST', '/api/v7/cross-paper/verify', {'document': doc, 'allow_network': False})
                    latencies_ms.append(ms)
                    _check(st == 200 and cp.get('schema_version') == 'lunheng.cross-paper-evidence.v7', 'v7_cross_paper', st, cp)
                    scenario_counts['v7_cross_paper_runs'] += 1

                    st, rev, ms = _http_json(base_url, 'POST', '/api/review', doc)
                    latencies_ms.append(ms)
                    _check(st == 200, 'review', st, rev)

                    st, dq, ms = _http_json(base_url, 'POST', '/api/v7/deep-quality', {'document': doc, 'review': rev})
                    latencies_ms.append(ms)
                    _check(st == 200 and dq.get('auto_rewrite_applied') is False, 'v7_deep_quality', st, dq)
                    scenario_counts['v7_deep_quality_runs'] += 1

                    st, intel, ms = _http_json(base_url, 'POST', '/api/v6/evidence-intelligence', {'document': doc, 'review': rev})
                    latencies_ms.append(ms)
                    _check(st == 200, 'v6_evidence_intel', st, intel)
                    scenario_counts['evidence_intel_runs'] += 1

                    # 4. V7 Fixed Dynamic Replanner + HITL + Fault Injection WAL Recovery + Cancel
                    if cycles % 3 == 1:
                        st, run, ms = _http_json(base_url, 'POST', '/api/v6/agent/runs', {
                            'document': fixtures['qasper_mutated'],
                            'goal': '全面检查这篇论文的结果、方法、图表和结论一致性并触发动态重规划与人工确认',
                            'project_id': active_pid,
                            'budget': {'max_tool_calls': 14, 'max_wall_s': 60, 'max_retries': 2},
                            'force_new': True,
                        })
                        latencies_ms.append(ms)
                        _check(st == 200 and run.get('status') == 'awaiting_human', 'v7_agent_hitl_start', st, run)
                        cp_item = next(c for c in run['checkpoints'] if c['status'] == 'pending')
                        st, resumed, ms = _http_json(base_url, 'POST', '/api/v6/agent/runs/resume', {
                            'run_id': run['run_id'], 'document': fixtures['qasper_mutated'],
                            'checkpoint_id': cp_item['checkpoint_id'], 'decision': 'approve',
                            'author_note': f'V7 soak cycle {cycles} approval',
                        })
                        latencies_ms.append(ms)
                        _check(st == 200 and resumed.get('status') == 'completed' and resumed['usage']['skipped_already_completed_count'] > 0, 'v7_agent_hitl_resume', st, resumed)
                        scenario_counts['agent_dynamic_replan_hitl'] += 1
                    elif cycles % 3 == 2:
                        st, frun, ms = _http_json(base_url, 'POST', '/api/v6/agent/runs', {
                            'document': fixtures['qasper_repaired'],
                            'goal': '核查统计数据与投稿就绪',
                            'project_id': active_pid,
                            'budget': {'max_tool_calls': 10, 'max_wall_s': 60, 'max_retries': 1},
                            'inject_failure_step': 'submission_readiness',
                            'force_new': True,
                        })
                        latencies_ms.append(ms)
                        _check(st == 200 and frun.get('status') == 'failed', 'v7_agent_fault_start', st, frun)
                        st, rec, ms = _http_json(base_url, 'POST', '/api/v6/agent/runs/resume', {
                            'run_id': frun['run_id'], 'document': fixtures['qasper_repaired'],
                        })
                        latencies_ms.append(ms)
                        _check(st == 200 and rec.get('status') == 'completed' and rec['usage']['skipped_already_completed_count'] > 0, 'v7_agent_fault_resume', st, rec)
                        scenario_counts['agent_fault_recovery_runs'] += 1
                    else:
                        st, prun, ms = _http_json(base_url, 'POST', '/api/v6/agent/runs', {
                            'document': doc, 'goal': '检查统计与投稿准备', 'project_id': active_pid,
                            'budget': {'max_tool_calls': 1, 'max_wall_s': 30, 'max_retries': 1}, 'force_new': True,
                        })
                        latencies_ms.append(ms)
                        _check(st == 200 and prun.get('status') == 'paused', 'v7_agent_pause', st, prun)
                        st, crun, ms = _http_json(base_url, 'POST', '/api/v6/agent/runs/cancel', {
                            'run_id': prun['run_id'], 'reason': f'v7 soak cancel {cycles}',
                        })
                        latencies_ms.append(ms)
                        _check(st == 200 and crun.get('status') == 'cancelled', 'v7_agent_cancel', st, crun)
                        scenario_counts['agent_cancel_runs'] += 1

                    # 5. Controlled malformed input (400) + Periodic 12/12 Security & 3-Pillar Benchmarks
                    st, bad, ms = _http_json(base_url, 'POST', '/api/v7/deep-quality', {'document': 'invalid'})
                    latencies_ms.append(ms)
                    _check(st == 400, 'v7_malformed_400', st, bad)
                    scenario_counts['controlled_error_injections'] += 1

                    if cycles % 10 == 0:
                        st, sec, ms = _http_json(base_url, 'GET', '/api/v7/security/audit')
                        latencies_ms.append(ms)
                        _check(st == 200 and sec.get('passed_checks') == 12 and sec.get('all_passed') is True, 'v7_security_12', st, sec)
                        scenario_counts['v7_security_audits'] += 1

                    if cycles % 15 == 0:
                        suite_pick = ('core', 'multimodal', 'cross_paper')[(cycles // 15) % 3]
                        payload = {'suite': suite_pick, 'repeats': 1, 'save': False}
                        if suite_pick == 'core':
                            payload['modes'] = ['pure_rules_v5', 'v7_agent_planner']
                        st, bm, ms = _http_json(base_url, 'POST', '/api/v7/benchmark/run', payload, timeout=120)
                        latencies_ms.append(ms)
                        if suite_pick == 'core':
                            _check(st == 200 and bm['mode_metrics']['v7_agent_planner']['passed_cases'] == 15, 'v7_bench_core_15', st, bm)
                        else:
                            _check(st == 200 and bm['passed_cases'] == 12, f'v7_bench_{suite_pick}_12', st, bm)
                        scenario_counts['benchmark_slices'] += 1

                except Exception as exc:
                    errors.append({
                        'cycle': cycles,
                        'timestamp_utc': _utc_now(),
                        'error': f'{type(exc).__name__}: {exc}',
                    })

                now = time.monotonic()
                if now - last_sample_t >= 60.0:
                    resource_samples.append(_sample_process_metrics(tmp_path))
                    last_sample_t = now
                if now - last_checkpoint_t >= 180.0:
                    if len(portable_checks) < 3 and (now - t_start) >= 600.0 * len(portable_checks):
                        pm = _probe_portable_subprocess(workspace_root)
                        portable_checks.append({'stage': f'mid_{len(portable_checks)}', **pm})
                        scenario_counts['portable_lifecycle_probes'] += 1
                        if not pm.get('ok'):
                            errors.append({'cycle': cycles, 'step': 'portable_mid_probe', 'detail': pm})
                    output_path.write_text(json.dumps({
                        'schema_version': 'lunheng.v7-soak.v1',
                        'status': 'running',
                        'started_at_utc': started_at,
                        'elapsed_seconds': round(now - t_start, 2),
                        'target_seconds': duration_seconds,
                        'cycles': cycles,
                        'error_count': len(errors),
                        'scenario_counts': scenario_counts,
                        'latest_resource': resource_samples[-1],
                    }, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
                    last_checkpoint_t = now

                remaining = deadline - time.monotonic()
                if remaining > 0 and pace_seconds > 0:
                    time.sleep(min(pace_seconds, remaining))

            pf = _probe_portable_subprocess(workspace_root)
            portable_checks.append({'stage': 'end', **pf})
            scenario_counts['portable_lifecycle_probes'] += 1
            if not pf.get('ok'):
                errors.append({'cycle': cycles, 'step': 'portable_end_probe', 'detail': pf})
            resource_samples.append(_sample_process_metrics(tmp_path))
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)

    ended_at = _utc_now()
    elapsed = round(time.monotonic() - t_start, 2)
    rss_values = [s['rss_mb'] for s in resource_samples if s.get('rss_mb') is not None]
    handle_values = [s['handle_count'] for s in resource_samples if s.get('handle_count') is not None]
    db_values = [s['db_total_kb'] for s in resource_samples if s.get('db_total_kb') is not None]
    sorted_lat = sorted(latencies_ms)
    p95_lat = sorted_lat[int(0.95 * (len(sorted_lat) - 1))] if sorted_lat else 0.0

    receipt = {
        'schema_version': 'lunheng.v7-soak.v1',
        'status': 'passed' if (len(errors) == 0 and (max_cycles > 0 or elapsed >= duration_seconds - 1.0)) else 'failed',
        'version': 'LunHeng Flagship V7',
        'started_at_utc': started_at,
        'ended_at_utc': ended_at,
        'elapsed_seconds': elapsed,
        'target_seconds': duration_seconds,
        'cycles': cycles,
        'total_http_requests': len(latencies_ms),
        'provider_calls': 0,
        'error_count': len(errors),
        'errors': errors,
        'scenario_counts': scenario_counts,
        'latency_ms': {
            'avg': round(statistics.mean(latencies_ms), 2) if latencies_ms else 0.0,
            'median': round(statistics.median(latencies_ms), 2) if latencies_ms else 0.0,
            'p95': round(p95_lat, 2),
            'max': round(max(latencies_ms), 2) if latencies_ms else 0.0,
        },
        'resource_summary': {
            'start_rss_mb': rss_values[0] if rss_values else None,
            'post_warmup_rss_mb': post_warmup_rss_mb,
            'end_rss_mb': rss_values[-1] if rss_values else None,
            'max_rss_mb': max(rss_values) if rss_values else None,
            'rss_delta_mb': round(rss_values[-1] - rss_values[0], 2) if len(rss_values) >= 2 else 0.0,
            'post_warmup_rss_delta_mb': round(rss_values[-1] - post_warmup_rss_mb, 2) if (post_warmup_rss_mb is not None and rss_values) else 0.0,
            'start_handles': handle_values[0] if handle_values else None,
            'post_warmup_handles': post_warmup_handles,
            'end_handles': handle_values[-1] if handle_values else None,
            'max_handles': max(handle_values) if handle_values else None,
            'start_db_kb': db_values[0] if db_values else None,
            'end_db_kb': db_values[-1] if db_values else None,
            'sample_count': len(resource_samples),
        },
        'portable_lifecycle_checks': portable_checks,
        'resource_samples': resource_samples,
    }
    output_path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({
        'status': receipt['status'],
        'elapsed_seconds': receipt['elapsed_seconds'],
        'cycles': receipt['cycles'],
        'total_http_requests': receipt['total_http_requests'],
        'error_count': receipt['error_count'],
        'resource_summary': receipt['resource_summary'],
        'output': str(output_path),
    }, ensure_ascii=False))
    if receipt['status'] != 'passed':
        sys.exit(1)
    return receipt


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--duration-seconds', type=int, default=1810)
    parser.add_argument('--pace-seconds', type=float, default=1.5)
    parser.add_argument('--max-cycles', type=int, default=0)
    parser.add_argument('--output', type=Path, default=DEMO_ROOT / 'evidence' / 'soak' / 'v7_30min_soak_final.json')
    args = parser.parse_args()
    run_soak(args.duration_seconds, args.output, pace_seconds=args.pace_seconds, max_cycles=args.max_cycles)
