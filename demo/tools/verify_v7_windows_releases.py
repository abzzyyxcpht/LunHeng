# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Clean-environment acceptance verifier for all 3 unified V7 Windows releases:
  1. LunHeng-Portable/ (directory runtime, first/second launch, graceful degradation)
  2. 论衡-Windows-x64-免安装.zip (clean Chinese+space path extract, zero dev env)
  3. 论衡安装程序.exe (NSIS silent install into Chinese+space dir, launch, user-data preservation, silent uninstall)
"""
from __future__ import annotations

import base64
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen
import zipfile

WORKSPACE = Path(__file__).resolve().parents[2]
DEMO_ROOT = WORKSPACE / 'demo'
OUT_PATH = DEMO_ROOT / 'evidence' / 'release' / 'v7_windows_clean_env_verification.json'


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def _http_json(base: str, method: str, path: str, payload: dict | None = None, timeout: int = 45) -> tuple[int, dict]:
    data = json.dumps(payload, ensure_ascii=False).encode('utf-8') if payload is not None else None
    headers = {'Content-Type': 'application/json'} if data is not None else {}
    req = Request(f'{base}{path}', data=data, headers=headers, method=method)
    try:
        with urlopen(req, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read().decode('utf-8'))
    except HTTPError as err:
        raw = err.read().decode('utf-8', errors='replace')
        try:
            parsed = json.loads(raw)
        except Exception:
            parsed = {'raw': raw[:200]}
        return err.code, parsed


def _clean_env() -> dict[str, str]:
    """Strip dev PYTHONPATH / VIRTUAL_ENV to prove zero dev-environment dependency."""
    env = dict(os.environ)
    for k in ('PYTHONPATH', 'VIRTUAL_ENV', 'PYTHONHOME', 'CONDA_PREFIX', 'CONDA_DEFAULT_ENV'):
        env.pop(k, None)
    return env


def _probe_runtime_dir(app_dir: Path, profile_dir: Path, label: str, verify_persisted_project_id: str = '') -> dict:
    py = app_dir / 'runtime' / 'python.exe'
    src = app_dir / 'source'
    exe = app_dir / '论衡.exe'
    assert py.is_file(), f'{label}: missing runtime/python.exe'
    assert src.is_dir(), f'{label}: missing source/'
    assert exe.is_file(), f'{label}: missing 论衡.exe'

    # Verify V7 core files exist inside packaged source
    required_v7 = [
        'prototype/multimodal_figure_engine.py',
        'prototype/cross_paper_evidence.py',
        'prototype/deep_quality_engine.py',
        'prototype/project_knowledge_space.py',
        'prototype/v7_model_eval.py',
        'prototype/v7_security_compliance.py',
        'prototype/v7_api_bridge.py',
        'prototype/web/v7_flagship.css',
        'prototype/web/v7_multimodal_reader.js',
        'prototype/web/v7_knowledge_and_quality.js',
        'prototype/web/v7_benchmark_dashboard.js',
    ]
    missing = [r for r in required_v7 if not (src / r).is_file()]
    if missing:
        return {'label': label, 'ok': False, 'missing_v7_files': missing}

    t0 = time.perf_counter()
    profile_dir.mkdir(parents=True, exist_ok=True)
    proc = subprocess.Popen(
        [str(py), '-B', '-X', 'utf8', '-m', 'prototype.desktop_web', str(profile_dir)],
        cwd=str(src),
        env=_clean_env(),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
    )
    # Verify unified V7.0.0 release manifest
    manifest_path = app_dir / 'release-manifest.json'
    manifest_info = {}
    if manifest_path.is_file():
        try:
            manifest_info = json.loads(manifest_path.read_text(encoding='utf-8'))
        except Exception:
            manifest_info = {}
    checks: dict[str, object] = {
        'manifest_v7_0_0': manifest_info.get('version') == '7.0.0',
        'source_tree_sha256': manifest_info.get('source_tree_sha256', ''),
        'launcher_sha256': manifest_info.get('launcher_sha256', ''),
    }
    stderr_snippet = ''
    try:
        port_line = proc.stdout.readline(32).strip() if proc.stdout else b''
        checks['port_ready'] = port_line.isdigit()
        if not port_line.isdigit():
            raise RuntimeError(f'desktop_web did not emit port: {port_line!r}')
        base = f'http://127.0.0.1:{int(port_line)}'

        st, health = _http_json(base, 'GET', '/api/health')
        checks['health_200'] = (st == 200 and bool(health.get('ok')))

        st, tools = _http_json(base, 'GET', '/api/v7/tools')
        checks['v7_tools_16'] = (st == 200 and len(tools.get('tools') or []) == 16)

        st, sec = _http_json(base, 'GET', '/api/v7/security/audit')
        checks['v7_security_12_of_12'] = (st == 200 and sec.get('passed_checks') == 12 and bool(sec.get('all_passed')))

        # Test real QASPER archive multimodal figure extraction + PNG graceful degradation without PIL/numpy
        st, loaded = _http_json(base, 'POST', '/api/load-fixture', {'fixture_id': 'qasper_mutated'})
        checks['qasper_load'] = (st == 200)
        doc = loaded.get('document') or {}
        st, figs = _http_json(base, 'POST', '/api/v7/figures/analyze', {'document': doc, 'fixture_id': 'qasper_mutated'})
        checks['v7_figures_qasper'] = (st == 200 and len(figs.get('figures') or []) >= 2)

        # SVG vector chart works even in pure-stdlib Portable runtime
        svg_path = src / 'prototype' / 'data' / 'v7_figures' / 'fig_vector_bar_chart.svg'
        if svg_path.is_file():
            b64 = base64.b64encode(svg_path.read_bytes()).decode('ascii')
            st, svgr = _http_json(base, 'POST', '/api/v7/figures/analyze', {'image_base64': b64, 'filename': 'fig_vector_bar_chart.svg'})
            checks['v7_svg_vector_portable'] = (st == 200 and len(svgr.get('figures') or []) == 1)

        st, cp = _http_json(base, 'POST', '/api/v7/cross-paper/verify', {'document': doc, 'allow_network': False})
        checks['v7_cross_paper'] = (st == 200 and cp.get('schema_version') == 'lunheng.cross-paper-evidence.v7')

        st, dq = _http_json(base, 'POST', '/api/v7/deep-quality', {'document': doc})
        checks['v7_deep_quality'] = (st == 200 and dq.get('schema_version') == 'lunheng.deep-quality.v7')

        # Project creation + author-only confirmed_fact gate + user data persistence
        if verify_persisted_project_id:
            st_p, pspace = _http_json(base, 'GET', f'/api/v7/project-space?project_id={verify_persisted_project_id}')
            mems = (pspace.get('memories') or pspace.get('memory') or []) if isinstance(pspace, dict) else []
            checks['restart_persisted_memory_readback'] = (
                st_p == 200 and any(m.get('title') == 'Clean Env Persistence Fact' for m in mems)
            )
        st, proj = _http_json(base, 'POST', '/api/projects', {'name': f'洁净测试项目 {label}', 'venue_target': 'ACL'})
        checks['project_create'] = (st == 200)
        pid = (proj.get('project') or {}).get('id', '')
        st, denied = _http_json(base, 'POST', '/api/v7/project-space/memory', {
            'project_id': pid, 'memory_type': 'confirmed_fact', 'actor': 'agent', 'content': 'blocked',
        })
        checks['author_only_gate_403'] = (st == 403)
        st, saved = _http_json(base, 'POST', '/api/v7/project-space/memory', {
            'project_id': pid, 'memory_type': 'confirmed_fact', 'actor': 'author',
            'title': 'Clean Env Persistence Fact', 'content': 'Persisted across restart',
        })
        checks['author_memory_saved'] = (st == 200)
        checks['saved_project_id'] = pid
    except Exception as exc:
        checks['exception'] = f'{type(exc).__name__}: {exc}'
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
        if proc.stderr:
            stderr_snippet = proc.stderr.read().decode('utf-8', errors='replace')[-400:]

    checks['clean_exit_0'] = (proc.returncode == 0)
    bool_checks = [v for k, v in checks.items() if isinstance(v, bool)]
    ok = all(bool_checks) and 'exception' not in checks
    return {
        'label': label,
        'app_dir': str(app_dir),
        'profile_dir': str(profile_dir),
        'ok': ok,
        'exit_code': proc.returncode,
        'elapsed_ms': round((time.perf_counter() - t0) * 1000.0, 1),
        'checks': checks,
        'stderr_tail': stderr_snippet if not ok else '',
    }


def main() -> int:
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    portable_dir = WORKSPACE / 'LunHeng-Portable'
    zip_path = WORKSPACE / '论衡-Windows-x64-免安装.zip'
    installer_path = WORKSPACE / '论衡安装程序.exe'

    results: dict[str, object] = {
        'schema_version': 'lunheng.v7-windows-clean-env-verification.v1',
        'verified_at_utc': datetime.now(timezone.utc).isoformat(),
        'platform': sys.platform,
        'artifacts': {},
        'runs': [],
    }

    for key, p in [('portable_exe', portable_dir / '论衡.exe'), ('portable_zip', zip_path), ('nsis_installer', installer_path)]:
        results['artifacts'][key] = {
            'path': str(p),
            'exists': p.is_file(),
            'bytes': p.stat().st_size if p.is_file() else 0,
            'sha256': _sha256(p) if p.is_file() else None,
            'mtime_utc': datetime.fromtimestamp(p.stat().st_mtime, timezone.utc).isoformat() if p.is_file() else None,
        }

    with tempfile.TemporaryDirectory(prefix='论衡 V7 洁净环境 ') as tmp_root_str:
        tmp_root = Path(tmp_root_str)

        # 1. Portable first launch + second launch (data persistence readback)
        p_prof = tmp_root / '便携版 用户数据'
        r1 = _probe_runtime_dir(portable_dir, p_prof, 'portable_launch_1')
        pid1 = str((r1.get('checks') or {}).get('saved_project_id') or '')
        r2 = _probe_runtime_dir(portable_dir, p_prof, 'portable_launch_2_restart', verify_persisted_project_id=pid1)
        results['runs'].extend([r1, r2])

        # 2. Portable ZIP CRC + clean extract into Chinese+space path + boot
        zip_extract = tmp_root / '免安装 ZIP 解压目录'
        with zipfile.ZipFile(zip_path) as zf:
            bad = zf.testzip()
            assert bad is None, f'ZIP CRC error in {bad}'
            zf.extractall(zip_extract)
        r_zip = _probe_runtime_dir(zip_extract, tmp_root / 'ZIP 用户数据', 'portable_zip_clean_chinese_path')
        results['runs'].append(r_zip)

        # 3. NSIS Installer silent install -> boot -> verify user data -> silent uninstall
        # Per NSIS manual §3.2.1, /D= MUST be the final parameter and MUST NOT be quoted even with spaces.
        inst_dir = tmp_root / '安装目录 论衡 V7'
        inst_prof = tmp_root / '安装版 用户数据'
        inst_cmd = f'"{installer_path}" /S /D={inst_dir}'
        inst_proc = subprocess.run(
            inst_cmd,
            capture_output=True,
            timeout=120,
        )
        # NSIS /S returns immediately or waits; wait up to 45s for 卸载论衡.exe & python.exe
        uninst_exe = inst_dir / '卸载论衡.exe'
        deadline = time.monotonic() + 45.0
        while time.monotonic() < deadline and not (uninst_exe.is_file() and (inst_dir / 'runtime' / 'python.exe').is_file()):
            time.sleep(0.5)
        install_ok = (inst_proc.returncode == 0 and (inst_dir / '论衡.exe').is_file() and uninst_exe.is_file())
        r_inst = _probe_runtime_dir(inst_dir, inst_prof, 'nsis_installed_clean_chinese_path') if install_ok else {
            'label': 'nsis_installed_clean_chinese_path', 'ok': False, 'install_returncode': inst_proc.returncode
        }
        r_inst['nsis_install_ok'] = install_ok

        # Silent uninstall & verify app removed while user profile preserved
        uninst_ok = False
        user_data_preserved = False
        if uninst_exe.is_file():
            u_proc = subprocess.run([str(uninst_exe), '/S'], capture_output=True, timeout=120)
            u_deadline = time.monotonic() + 45.0
            while time.monotonic() < u_deadline and (inst_dir / '论衡.exe').is_file():
                time.sleep(0.5)
            uninst_ok = (u_proc.returncode == 0 and not (inst_dir / '论衡.exe').is_file())
            user_data_preserved = (inst_prof / 'projects.sqlite3').is_file()
        r_inst['nsis_uninstall_ok'] = uninst_ok
        r_inst['user_data_preserved_after_uninstall'] = user_data_preserved
        r_inst['ok'] = bool(r_inst.get('ok') and install_ok and uninst_ok and user_data_preserved)
        results['runs'].append(r_inst)

    tree_hashes = {str((r.get('checks') or {}).get('source_tree_sha256') or '') for r in results['runs']}
    launcher_hashes = {str((r.get('checks') or {}).get('launcher_sha256') or '') for r in results['runs']}
    unified_consistent = (len(tree_hashes) == 1 and '' not in tree_hashes and len(launcher_hashes) == 1 and '' not in launcher_hashes)
    results['unified_manifest_consistency'] = {
        'consistent': unified_consistent,
        'source_tree_sha256': next(iter(tree_hashes)) if len(tree_hashes) == 1 else sorted(tree_hashes),
        'launcher_sha256': next(iter(launcher_hashes)) if len(launcher_hashes) == 1 else sorted(launcher_hashes),
    }
    all_passed = all(bool(r.get('ok')) for r in results['runs']) and unified_consistent
    results['all_passed'] = all_passed
    OUT_PATH.write_text(json.dumps(results, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({
        'all_passed': all_passed,
        'runs': [{k: r.get(k) for k in ('label', 'ok', 'exit_code', 'elapsed_ms', 'nsis_install_ok', 'nsis_uninstall_ok', 'user_data_preserved_after_uninstall')} for r in results['runs']],
        'artifacts': {k: {'bytes': v['bytes'], 'sha256': (v['sha256'] or '')[:16]} for k, v in results['artifacts'].items()},
        'output': str(OUT_PATH),
    }, ensure_ascii=False, indent=2))
    return 0 if all_passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
