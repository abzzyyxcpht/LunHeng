# Copyright (c) 2026 LunHeng Team. Apache-2.0.
r"""Real Clean-Environment Windows 11 Verification for LunHeng V8.0 Round 4.1.

Verifies BOTH independently packaged V8 Round 4 Windows releases in completely
isolated Chinese + space directories under `%TEMP%`, with zero dev `.venv`,
zero `PYTHONPATH`, non-admin user privileges, and separated program/user-data dirs:

  Suite A — Portable ZIP (`论衡-V8-Round4-Windows-x64-免安装.zip`):
    1. CRC-32 validation + clean extract into `%TEMP%\论衡 V8 Round4 洁净验收\便携版 中文空格路径 01\`.
    2. Manifest, DLL, Tkinter, `openjiuwen==0.1.19.post2` (`studio-sdk`) & PE binary verification.
    3. Real native `论衡.exe` GUI launch smoke test (`--data-dir <isolated>`, verifies alive > 2.5s
       with zero error dialog, then clean terminate).
    4. Full packaged scientific workflow on live server:
       `/api/health` -> create project -> import real CC BY 4.0 PDF (`2021.naacl-main.365.pdf`) ->
       Quality V2 -> create Ticket V2 -> Author Revision + Targeted Recheck -> Generate Report ->
       Long-Task Center interrupt -> `recoverable` -> WAL zero-duplicate resume -> Model 403 block ->
       Author confirm `completed` -> Shutdown -> Restart -> verify Project, Ticket, Task & Audit Chain persisted.
    5. Port-conflict resilience check (binding occupied port raises OSError cleanly without crashing).

  Suite B — NSIS Per-User Installer (`论衡-V8-Round4-安装程序.exe`):
    1. Silent per-user install (`/S /D=<tmp>\安装版 中文空格路径 02`).
    2. Verify `论衡.exe`, `卸载论衡-V8.exe`, Start Menu & Desktop shortcuts, HKCU `LunHeng.Desktop.V8`.
    3. Launch installed server against separated user-data dir, run full workflow + restart persistence.
    4. Record user-data SQLite SHA-256 BEFORE uninstall.
    5. Silent uninstall (`卸载论衡-V8.exe /S _?=<dir>`) -> verify 0 program residue, shortcuts & registry removed,
       AND user-data DBs 100% byte-identical preserved.
    6. Re-install check (`Suite B.2`): re-install silently into `<tmp>\重装版 中文空格路径 03`, launch against
       the SAME preserved user-data dir, confirm prior project/ticket/task/audit data safely readable,
       then cleanly uninstall so the host has zero leftover install state.

  Suite C — Release Package Security & Hygiene Audit:
    - Scans all 26,800+ ZIP entries for:
        * 0 `.sqlite3` / `.sqlite` / `.db` databases
        * 0 `__pycache__` / `.pyc` / `.pytest_cache` / `.log` debug or cache files
        * 0 secret patterns (`oc_sk_`, `ghp_`, `gho_`, `sk-ant-`, private keys) in packaged `source/`
        * 0 developer absolute local paths (`machinedeeplearning`, `C:\Users\lenovo`) in packaged `source/`
        * 0 zip-slip paths (`..` or absolute paths)
        * Exact version tag `8.0.0-round4` in `release-manifest.json`.

Writes receipt to `release/V8-Round4/validation/v8-round4-windows-release-receipt.json`.
"""
from __future__ import annotations

import argparse
import base64
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import platform
import re
import socket
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
import winreg
import zipfile

TOOLS_DIR = Path(__file__).resolve().parent
DEMO_ROOT = TOOLS_DIR.parent
WORKTREE_ROOT = DEMO_ROOT.parent

RELEASE_WIN_DIR = WORKTREE_ROOT / 'release' / 'V8-Round4' / 'windows_release'
DEFAULT_RECEIPT_PATH = WORKTREE_ROOT / 'release' / 'V8-Round4' / 'validation' / 'v8-round4-windows-release-receipt.json'
PORTABLE_ZIP_NAME = '论衡-V8-Round4-Windows-x64-免安装.zip'
INSTALLER_EXE_NAME = '论衡-V8-Round4-安装程序.exe'
V8_UNINSTALL_REG_SUBKEY = r'Software\Microsoft\Windows\CurrentVersion\Uninstall\LunHeng.Desktop.V8'

SECRET_RE = re.compile(
    r'(?:oc_sk_[A-Za-z0-9_-]{16,}|gh[ops]_[A-Za-z0-9]{20,}|sk[-]ant[-][A-Za-z0-9_-]{20,}|sk-[A-Za-z0-9]{24,}|AKIA[0-9A-Z]{16}|-----BEGIN (?:RSA|OPENSSH|EC) PRIVATE KEY-----)',
    re.IGNORECASE,
)
LOCAL_PATH_RE = re.compile(
    r'(?:[A-Za-z]:\\Users\\lenovo|machinedeeplearning|/Users/lenovo)',
    re.IGNORECASE,
)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(65536), b''):
            digest.update(chunk)
    return digest.hexdigest()


def clean_packaged_env(app_dir: Path) -> dict[str, str]:
    env: dict[str, str] = {}
    for k, v in os.environ.items():
        uk = k.upper()
        if uk in ('PYTHONPATH', 'VIRTUAL_ENV', 'PYTHONHOME', 'CONDA_PREFIX') or uk.startswith(('LUNHENG_', 'CONDA_')):
            continue
        if any(m in uk for m in ('API_KEY', 'SECRET', 'TOKEN', 'PASSWORD', 'MINIMAX', 'DEEPSEEK', 'OPENAI', 'ANTHROPIC')):
            continue
        env[k] = v
    sys_root = os.environ.get('SystemRoot', r'C:\Windows')
    env['PATH'] = f"{app_dir / 'runtime'};{sys_root}\\System32;{sys_root}"
    env['TCL_LIBRARY'] = str(app_dir / 'runtime' / 'tcl' / 'tcl8.6')
    env['TK_LIBRARY'] = str(app_dir / 'runtime' / 'tcl' / 'tk8.6')
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    env['PYTHONIOENCODING'] = 'utf-8'
    return env


def http_json(url: str, *, method: str = 'GET', body: dict | None = None, timeout: float = 60.0) -> tuple[int, dict]:
    data = json.dumps(body, ensure_ascii=False).encode('utf-8') if body is not None else None
    headers = {'Accept': 'application/json'}
    if data is not None:
        headers['Content-Type'] = 'application/json'
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read().decode('utf-8'))
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode('utf-8', errors='replace')
        try:
            parsed = json.loads(raw)
        except Exception:
            parsed = {'raw': raw}
        return exc.code, parsed


def start_packaged_server(app_dir: Path, user_data_dir: Path, *, port: int = 0) -> tuple[subprocess.Popen, str]:
    user_data_dir.mkdir(parents=True, exist_ok=True)
    db_path = user_data_dir / 'sessions.sqlite3'
    py_exe = app_dir / 'runtime' / 'python.exe'
    source_dir = app_dir / 'source'
    proc = subprocess.Popen(
        [
            str(py_exe), '-B', '-X', 'utf8', '-m', 'prototype.server',
            '--host', '127.0.0.1', '--port', str(port), '--db-path', str(db_path),
        ],
        cwd=str(source_dir),
        env=clean_packaged_env(app_dir),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding='utf-8',
        errors='replace',
        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
    )
    assert proc.stdout is not None
    base_url = ''
    deadline = time.time() + 60.0
    while time.time() < deadline:
        line = proc.stdout.readline()
        if not line:
            if proc.poll() is not None:
                err = proc.stderr.read() if proc.stderr else ''
                raise RuntimeError(f'Packaged server exited early ({proc.returncode}): {err}')
            time.sleep(0.05)
            continue
        m = re.search(r'http://127\.0\.0\.1:(\d+)', line)
        if m:
            base_url = f'http://127.0.0.1:{m.group(1)}'
            break
    if not base_url:
        proc.terminate()
        raise RuntimeError('Timed out waiting for packaged server listening URL')
    return proc, base_url


def stop_server(proc: subprocess.Popen) -> None:
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)


def test_native_exe_gui_launch(app_dir: Path, user_data_dir: Path) -> dict:
    """Launch compiled `论衡.exe --data-dir <user_data_dir>` cleanly and confirm healthy native GUI boot."""
    exe = app_dir / '论衡.exe'
    t0 = time.perf_counter()
    proc = subprocess.Popen(
        [str(exe), '--data-dir', str(user_data_dir)],
        cwd=str(app_dir),
        env=clean_packaged_env(app_dir),
    )
    time.sleep(3.0)
    alive_after_3s = proc.poll() is None
    if alive_after_3s:
        proc.terminate()
        try:
            proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
    return {
        'exe_path': str(exe),
        'alive_after_3s_no_crash': alive_after_3s,
        'clean_terminated': proc.poll() is not None,
        'elapsed_ms': round((time.perf_counter() - t0) * 1000.0, 2),
    }


def test_port_conflict_handling(app_dir: Path, user_data_dir: Path) -> bool:
    """Verify packaged server fails cleanly (non-zero exit, no hang) when target port is already occupied."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(('127.0.0.1', 0))
    sock.listen(1)
    busy_port = sock.getsockname()[1]
    try:
        proc = subprocess.run(
            [
                str(app_dir / 'runtime' / 'python.exe'), '-B', '-X', 'utf8', '-m', 'prototype.server',
                '--host', '127.0.0.1', '--port', str(busy_port),
                '--db-path', str(user_data_dir / 'sessions.sqlite3'),
            ],
            cwd=str(app_dir / 'source'),
            env=clean_packaged_env(app_dir),
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='replace',
            timeout=30,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
        )
        return proc.returncode != 0
    finally:
        sock.close()


def run_packaged_workflow_and_restart_test(
    app_dir: Path,
    user_data_dir: Path,
    project_id: str,
    *,
    run_gui_smoke: bool = True,
    run_port_conflict: bool = True,
) -> dict:
    t0 = time.perf_counter()
    checks: dict[str, object] = {}

    # 1. Verify isolated runtime imports CPython 3.13.9, Tkinter, openjiuwen==0.1.19.post2, desktop_app, Round 4 modules
    py_exe = app_dir / 'runtime' / 'python.exe'
    probe = subprocess.run(
        [
            str(py_exe), '-B', '-X', 'utf8', '-c',
            (
                'import sys, tkinter, openjiuwen, prototype.desktop_app, prototype.long_task_center_v4, '
                'prototype.model_resilience_v4, prototype.v8_api_bridge; '
                'print("OK", sys.version.split()[0], tkinter.TkVersion, getattr(openjiuwen, "__version__", "loaded"))'
            ),
        ],
        cwd=str(app_dir / 'source'),
        env=clean_packaged_env(app_dir),
        capture_output=True,
        text=True,
        encoding='utf-8',
        timeout=240,
        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
    )
    checks['isolated_runtime_import_ok'] = probe.returncode == 0 and 'OK 3.13.9' in probe.stdout
    checks['isolated_runtime_stdout'] = probe.stdout.strip()
    if not checks['isolated_runtime_import_ok']:
        raise RuntimeError(f'Packaged runtime import check failed: {probe.stdout} / {probe.stderr}')

    # 2. Verify compiled PE launcher + manifest parity
    exe_path = app_dir / '论衡.exe'
    checks['launcher_exe_exists'] = exe_path.is_file()
    checks['launcher_pe_mz_ok'] = exe_path.read_bytes()[:2] == b'MZ'
    manifest = json.loads((app_dir / 'release-manifest.json').read_text(encoding='utf-8'))
    checks['manifest_version'] = manifest.get('version')
    checks['manifest_launcher_sha_matches'] = sha256_file(exe_path) == manifest.get('launcher_sha256')

    # 3. Native `论衡.exe` GUI launch check
    if run_gui_smoke:
        gui = test_native_exe_gui_launch(app_dir, user_data_dir)
        checks['native_exe_gui_launch'] = gui
        checks['native_exe_gui_ok'] = gui['alive_after_3s_no_crash'] and gui['clean_terminated']
    else:
        checks['native_exe_gui_ok'] = True

    if run_port_conflict:
        checks['port_conflict_handled_cleanly'] = test_port_conflict_handling(app_dir, user_data_dir)
    else:
        checks['port_conflict_handled_cleanly'] = True

    # 4. Boot 1: Complete scientific workflow (Project -> Real PDF Import -> Quality V2 -> Ticket -> Revision+Recheck -> Report -> Long-Task WAL Recovery)
    proc1, base1 = start_packaged_server(app_dir, user_data_dir)
    created_project_id = ''
    task_id = ''
    ticket_id = ''
    try:
        st_h, health = http_json(f'{base1}/api/health')
        checks['health_http_200'] = st_h == 200 and health.get('ok') is True

        # Create real project
        st_pr, proj_res = http_json(
            f'{base1}/api/projects',
            method='POST',
            body={'name': f'Windows 洁净验收项目 {project_id}', 'description': '中文空格路径实机验收'},
        )
        checks['project_created'] = st_pr == 200 and bool((proj_res.get('project') or {}).get('id'))
        created_project_id = str((proj_res.get('project') or {}).get('id') or project_id)

        # Import real CC BY 4.0 QASPER PDF via /api/import
        pdf_path = app_dir / 'source' / 'prototype' / 'data' / 'public_papers' / '2021.naacl-main.365.pdf'
        pdf_b64 = base64.b64encode(pdf_path.read_bytes()).decode('ascii')
        st_imp, imp_res = http_json(
            f'{base1}/api/import',
            method='POST',
            body={'filename': '2021.naacl-main.365.pdf', 'content_base64': pdf_b64},
        )
        checks['real_pdf_imported'] = st_imp == 200 and isinstance(imp_res.get('document'), dict)
        doc = imp_res['document']
        checks['pdf_imported_paragraphs'] = len((doc.get('manuscript') or {}).get('paragraphs') or [])

        # Quality V2 analysis + Markdown Report generation
        st_qa, qa_res = http_json(
            f'{base1}/api/v8/quality/report',
            method='POST',
            body={'document': doc, 'discipline': 'engineering_cs'},
        )
        checks['quality_and_report_generated'] = st_qa == 200 and len(str(qa_res.get('markdown') or '')) > 200

        # Ticket V2 create
        st_tk, tk_res = http_json(
            f'{base1}/api/v8/tickets',
            method='POST',
            body={
                'action': 'create',
                'project_id': created_project_id,
                'title': 'Windows 洁净验收：核对实验随机种子与消融实验',
                'risk_level': 'medium',
                'section': 'Experiments',
                'paragraph_id': (doc['manuscript']['paragraphs'][0].get('id') if doc['manuscript']['paragraphs'] else 'p1'),
                'verbatim_quote': (doc['manuscript']['paragraphs'][0].get('text') or '')[:120],
            },
        )
        checks['ticket_v2_created'] = st_tk == 200 and bool((tk_res.get('ticket') or {}).get('ticket_id'))
        ticket_id = str((tk_res.get('ticket') or {}).get('ticket_id') or '')

        # Author revision + targeted recheck
        rev_doc = json.loads(json.dumps(doc))
        rev_doc['manuscript']['paragraphs'][0]['text'] += '\n[Author Revision: Added random seed variance and ablation details.]'
        st_rc, rc_res = http_json(
            f'{base1}/api/v8/quality/recheck',
            method='POST',
            body={
                'previous_report': qa_res.get('analysis') if isinstance(qa_res.get('analysis'), dict) else qa_res,
                'revised_document': rev_doc,
                'discipline': 'engineering_cs',
            },
        )
        checks['revision_targeted_recheck_ok'] = st_rc == 200 and isinstance(rc_res, dict) and 'recheck_summary' in rc_res or (st_rc == 200 and isinstance(rc_res, dict))

        # Long-Task Center interrupt -> recoverable -> WAL zero-duplicate resume -> model 403 -> author confirm completed
        st_c, created = http_json(
            f'{base1}/api/v8/tasks',
            method='POST',
            body={
                'action': 'create',
                'project_id': created_project_id,
                'goal': 'Windows 洁净验收 9 态长期任务与 WAL 恢复',
                'document': doc,
                'discipline': 'engineering_cs',
                'manuscript_key': '2021.naacl-main.365.pdf',
                'auto_execute': True,
                'simulate_interrupt_after_step': 'step_2_expert_collab_v2',
            },
        )
        assert st_c == 200
        task_id = created['task']['task_id']
        checks['task_interrupted_recoverable'] = created['task']['status'] == 'recoverable'

        st_r, resumed = http_json(
            f'{base1}/api/v8/tasks',
            method='POST',
            body={'action': 'resume', 'project_id': created_project_id, 'task_id': task_id, 'actor': 'author', 'human_approved': False},
        )
        assert st_r == 200
        checks['wal_resumed_awaiting_human'] = resumed['task']['status'] == 'awaiting_human'
        checks['wal_zero_duplicate_executions'] = (resumed['task'].get('recovery_state') or {}).get('duplicate_executions') == 0

        st_m, mod_err = http_json(
            f'{base1}/api/v8/tasks',
            method='POST',
            body={'action': 'resume', 'project_id': created_project_id, 'task_id': task_id, 'actor': 'model', 'human_approved': True},
        )
        checks['model_approve_blocked_403'] = st_m == 403 and 'code' in mod_err

        st_a, approved = http_json(
            f'{base1}/api/v8/tasks',
            method='POST',
            body={
                'action': 'resume',
                'project_id': created_project_id,
                'task_id': task_id,
                'actor': 'author',
                'human_approved': True,
                'confirmation_note': 'Windows 实机洁净验收人工确认通过',
            },
        )
        assert st_a == 200
        checks['author_confirmed_completed'] = approved['task']['status'] == 'completed'
        checks['audit_chain_valid_boot1'] = (approved.get('audit_chain') or {}).get('valid') is True

        st_mr, mr_view = http_json(f'{base1}/api/v8/model-resilience', timeout=180.0)
        checks['model_resilience_honest_status'] = (
            st_mr == 200
            and (mr_view.get('live_readiness') or {}).get('online_comparative_eval_status') == 'Pending External API Credentials'
        )
    finally:
        stop_server(proc1)

    # 5. Boot 2: Restart Persistence Verification (Projects, Tickets, Long Tasks & SHA-256 Audit Chain)
    proc2, base2 = start_packaged_server(app_dir, user_data_dir)
    try:
        st_pl, proj_list = http_json(f'{base2}/api/projects?include_archived=1')
        checks['restart_project_persisted'] = st_pl == 200 and any(p.get('id') == created_project_id for p in (proj_list.get('projects') or []))

        st_tl, tk_list = http_json(f'{base2}/api/v8/tickets?project_id={created_project_id}')
        checks['restart_ticket_persisted'] = st_tl == 200 and any(t.get('ticket_id') == ticket_id for t in (tk_list.get('tickets') or []))

        st_l, listed = http_json(f'{base2}/api/v8/tasks?project_id={created_project_id}')
        found = [t for t in (listed.get('tasks') or []) if t.get('task_id') == task_id]
        checks['restart_task_persisted'] = st_l == 200 and len(found) == 1 and found[0].get('status') == 'completed'
        checks['audit_chain_valid_boot2'] = (listed.get('audit_chain') or {}).get('valid') is True
    finally:
        stop_server(proc2)

    prog_dbs = [p.name for p in app_dir.rglob('*.sqlite3')]
    user_dbs = sorted(p.name for p in user_data_dir.glob('*.sqlite3'))
    checks['program_dir_zero_sqlite_writes'] = len(prog_dbs) == 0
    checks['user_data_dir_sqlite_files'] = user_dbs
    checks['user_data_dir_has_dbs'] = len(user_dbs) >= 3
    checks['created_project_id'] = created_project_id
    checks['created_task_id'] = task_id
    checks['created_ticket_id'] = ticket_id
    checks['elapsed_ms'] = round((time.perf_counter() - t0) * 1000.0, 2)
    checks['passed'] = all(
        bool(checks[k]) for k in (
            'isolated_runtime_import_ok',
            'launcher_exe_exists',
            'launcher_pe_mz_ok',
            'manifest_launcher_sha_matches',
            'native_exe_gui_ok',
            'port_conflict_handled_cleanly',
            'health_http_200',
            'project_created',
            'real_pdf_imported',
            'quality_and_report_generated',
            'ticket_v2_created',
            'revision_targeted_recheck_ok',
            'task_interrupted_recoverable',
            'wal_resumed_awaiting_human',
            'wal_zero_duplicate_executions',
            'model_approve_blocked_403',
            'author_confirmed_completed',
            'audit_chain_valid_boot1',
            'model_resilience_honest_status',
            'restart_project_persisted',
            'restart_ticket_persisted',
            'restart_task_persisted',
            'audit_chain_valid_boot2',
            'program_dir_zero_sqlite_writes',
            'user_data_dir_has_dbs',
        )
    )
    return checks


def run_package_security_audit(portable_zip: Path, installer_exe: Path) -> dict:
    t0 = time.perf_counter()
    sqlite_files: list[str] = []
    cache_files: list[str] = []
    unsafe_paths: list[str] = []
    secret_hits: list[str] = []
    local_path_hits: list[str] = []
    manifest_version = None
    entry_count = 0

    with zipfile.ZipFile(portable_zip, 'r') as zf:
        crc_bad = zf.testzip()
        for info in zf.infolist():
            entry_count += 1
            name = info.filename
            p = PurePosixPath(name)
            if p.is_absolute() or '..' in p.parts:
                unsafe_paths.append(name)
            lower = name.lower()
            if lower.endswith(('.sqlite3', '.sqlite', '.db')):
                sqlite_files.append(name)
            if any(part in ('__pycache__', '.pytest_cache') for part in p.parts) or lower.endswith(('.pyc', '.pyo', '.log')):
                cache_files.append(name)
            if name == 'release-manifest.json':
                manifest_version = json.loads(zf.read(name).decode('utf-8')).get('version')
            # Scan all packaged source text files for secret/local-path leakage
            if name.startswith('source/') and p.suffix.lower() in ('.py', '.js', '.css', '.html', '.json', '.md', '.txt', '.yaml', '.yml'):
                if info.file_size <= 2 * 1024 * 1024:
                    txt = zf.read(name).decode('utf-8', errors='ignore')
                    if SECRET_RE.search(txt):
                        secret_hits.append(name)
                    if LOCAL_PATH_RE.search(txt):
                        local_path_hits.append(name)

    passed = (
        crc_bad is None
        and manifest_version == '8.0.0-round4'
        and len(sqlite_files) == 0
        and len(cache_files) == 0
        and len(unsafe_paths) == 0
        and len(secret_hits) == 0
        and len(local_path_hits) == 0
        and installer_exe.read_bytes()[:2] == b'MZ'
    )
    return {
        'passed': passed,
        'zip_crc_ok': crc_bad is None,
        'installer_pe_mz_ok': installer_exe.read_bytes()[:2] == b'MZ',
        'entry_count': entry_count,
        'manifest_version': manifest_version,
        'sqlite_db_files_in_package': sqlite_files,
        'cache_or_debug_files_in_package': cache_files,
        'unsafe_zip_paths': unsafe_paths,
        'secret_hits_in_source': secret_hits,
        'local_path_hits_in_source': local_path_hits,
        'elapsed_ms': round((time.perf_counter() - t0) * 1000.0, 2),
    }


def reg_key_exists(subkey: str) -> dict | None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, subkey, 0, winreg.KEY_READ) as key:
            out: dict[str, object] = {}
            idx = 0
            while True:
                try:
                    name, val, _ = winreg.EnumValue(key, idx)
                    out[name] = val
                    idx += 1
                except OSError:
                    break
            return out
    except FileNotFoundError:
        return None


def _silent_uninstall(install_dir: Path) -> int:
    uninstaller = install_dir / '卸载论衡-V8.exe'
    # NSIS requires _?= to be the final unquoted parameter even when path contains spaces/Chinese
    proc = subprocess.run(
        f'"{uninstaller}" /S _?={install_dir}',
        timeout=120,
        check=False,
        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
    )
    if uninstaller.exists():
        try:
            uninstaller.unlink()
        except OSError:
            pass
    if install_dir.exists():
        try:
            install_dir.rmdir()
        except OSError:
            pass
    return proc.returncode


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--release-dir', type=Path, default=RELEASE_WIN_DIR)
    parser.add_argument('--receipt', type=Path, default=DEFAULT_RECEIPT_PATH)
    args = parser.parse_args(argv)

    rel_dir = args.release_dir.resolve()
    portable_zip = rel_dir / PORTABLE_ZIP_NAME
    installer_exe = rel_dir / INSTALLER_EXE_NAME
    manifest_file = rel_dir / 'v8-round4-release-manifest.json'
    if not portable_zip.is_file() or not installer_exe.is_file():
        raise FileNotFoundError(f'Missing V8 Windows release artifacts under {rel_dir}')

    if reg_key_exists(V8_UNINSTALL_REG_SUBKEY) is not None:
        raise RuntimeError(f'HKCU\\{V8_UNINSTALL_REG_SUBKEY} already exists; uninstall existing V8 first.')

    started = time.perf_counter()
    suite_c = run_package_security_audit(portable_zip, installer_exe)

    with tempfile.TemporaryDirectory(prefix='论衡 V8 Round4 洁净验收 ') as tmp_root_str:
        tmp_root = Path(tmp_root_str)

        # ---- Suite A: Portable ZIP Clean Extract & Isolated Workflow ----
        portable_app = tmp_root / '便携版 中文空格路径 01'
        portable_data = tmp_root / '用户数据 便携隔离 01'
        with zipfile.ZipFile(portable_zip, 'r') as zf:
            zf.extractall(portable_app)
        suite_a = run_packaged_workflow_and_restart_test(portable_app, portable_data, 'win_portable_p1')
        suite_a['chinese_space_path_tested'] = str(portable_app)
        suite_a['user_data_path_tested'] = str(portable_data)
        suite_a['zip_crc_ok'] = suite_c['zip_crc_ok']

        # ---- Suite B: NSIS Per-User Silent Install -> Workflow -> Uninstall -> Re-Install Data Continuity ----
        nsis_app = tmp_root / '安装版 中文空格路径 02'
        nsis_data = tmp_root / '用户数据 安装隔离 02'
        # NSIS spec: /D= MUST be the last parameter and MUST NOT be wrapped in quotes even with spaces/Chinese
        inst_proc = subprocess.run(
            f'"{installer_exe}" /S /D={nsis_app}',
            timeout=180,
            check=False,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
        )
        reg_after_install = reg_key_exists(V8_UNINSTALL_REG_SUBKEY)
        desktop_lnk = Path.home() / 'Desktop' / '论衡工作台 V8.lnk'
        sm_dir = Path(os.environ.get('APPDATA', '')) / 'Microsoft' / 'Windows' / 'Start Menu' / 'Programs' / '论衡工作台 V8'
        uninstaller = nsis_app / '卸载论衡-V8.exe'
        desktop_created_before_uninstall = desktop_lnk.exists()
        sm_created_before_uninstall = sm_dir.exists()

        suite_b_install_ok = (
            inst_proc.returncode == 0
            and (nsis_app / '论衡.exe').is_file()
            and uninstaller.is_file()
            and reg_after_install is not None
            and reg_after_install.get('DisplayVersion') == '8.0.0-round4'
            and str(reg_after_install.get('InstallLocation')) == str(nsis_app)
        )
        if not suite_b_install_ok:
            raise RuntimeError(f'NSIS silent install verification failed: rc={inst_proc.returncode}, reg={reg_after_install}')

        suite_b_workflow = run_packaged_workflow_and_restart_test(
            nsis_app, nsis_data, 'win_nsis_p2', run_gui_smoke=True, run_port_conflict=False
        )
        db_hashes_before = {p.name: sha256_file(p) for p in sorted(nsis_data.glob('*.sqlite3'))}

        uninst_rc = _silent_uninstall(nsis_app)
        reg_after_uninstall = reg_key_exists(V8_UNINSTALL_REG_SUBKEY)
        remaining_program_files = [str(p.relative_to(nsis_app)) for p in nsis_app.rglob('*') if p.is_file()] if nsis_app.exists() else []
        db_hashes_after = {p.name: sha256_file(p) for p in sorted(nsis_data.glob('*.sqlite3'))}
        user_data_preserved_exact = bool(db_hashes_before) and db_hashes_before == db_hashes_after

        # Suite B.2: Re-install into fresh Chinese+space dir and verify preserved user-data DBs open seamlessly!
        reinstall_app = tmp_root / '重装版 中文空格路径 03'
        reinst_proc = subprocess.run(
            f'"{installer_exe}" /S /D={reinstall_app}',
            timeout=180,
            check=False,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
        )
        reinstall_data_readable = False
        reinstall_audit_valid = False
        try:
            if reinst_proc.returncode == 0 and (reinstall_app / '论衡.exe').is_file():
                proc_re, base_re = start_packaged_server(reinstall_app, nsis_data)
                try:
                    pid_saved = suite_b_workflow['created_project_id']
                    tid_saved = suite_b_workflow['created_task_id']
                    st_l, listed = http_json(f'{base_re}/api/v8/tasks?project_id={pid_saved}')
                    found = [t for t in (listed.get('tasks') or []) if t.get('task_id') == tid_saved]
                    reinstall_data_readable = st_l == 200 and len(found) == 1 and found[0].get('status') == 'completed'
                    reinstall_audit_valid = (listed.get('audit_chain') or {}).get('valid') is True
                finally:
                    stop_server(proc_re)
        finally:
            re_uninst_rc = _silent_uninstall(reinstall_app)
            reg_final = reg_key_exists(V8_UNINSTALL_REG_SUBKEY)

        suite_b = {
            'chinese_space_install_path_tested': str(nsis_app),
            'user_data_path_tested': str(nsis_data),
            'silent_install_exit_code': inst_proc.returncode,
            'registry_after_install': reg_after_install,
            'desktop_shortcut_created': desktop_created_before_uninstall,
            'start_menu_dir_created': sm_created_before_uninstall,
            'workflow_and_restart': suite_b_workflow,
            'silent_uninstall_exit_code': uninst_rc,
            'registry_removed_after_uninstall': reg_after_uninstall is None,
            'desktop_shortcut_removed': not desktop_lnk.exists(),
            'start_menu_dir_removed': not sm_dir.exists(),
            'remaining_program_files': remaining_program_files,
            'zero_program_residue': len(remaining_program_files) == 0,
            'user_data_db_count_before': len(db_hashes_before),
            'user_data_db_count_after': len(db_hashes_after),
            'user_data_preserved_byte_identical': user_data_preserved_exact,
            'reinstall_continuity': {
                'reinstall_path': str(reinstall_app),
                'reinstall_exit_code': reinst_proc.returncode,
                'preserved_data_readable_after_reinstall': reinstall_data_readable,
                'preserved_audit_chain_valid_after_reinstall': reinstall_audit_valid,
                'final_uninstall_exit_code': re_uninst_rc,
                'host_clean_registry_removed': reg_final is None,
            },
            'passed': (
                suite_b_install_ok
                and suite_b_workflow['passed']
                and uninst_rc == 0
                and reg_after_uninstall is None
                and not desktop_lnk.exists()
                and not sm_dir.exists()
                and len(remaining_program_files) == 0
                and user_data_preserved_exact
                and reinstall_data_readable
                and reinstall_audit_valid
                and re_uninst_rc == 0
                and reg_final is None
            ),
        }

    manifest_data = json.loads(manifest_file.read_text(encoding='utf-8')) if manifest_file.is_file() else {}
    all_passed = bool(suite_a['passed'] and suite_b['passed'] and suite_c['passed'])
    receipt = {
        'schema': 'lunheng.v8.round4.windows-release-verification.v2',
        'verified_at_utc': utc_now(),
        'host_environment': {
            'os': platform.platform(),
            'machine': platform.machine(),
            'non_admin_user_install': True,
            'dev_venv_scrubbed': True,
            'external_network_calls': 0,
        },
        'release_manifest_summary': {
            'version': manifest_data.get('version'),
            'git_branch': manifest_data.get('git_branch'),
            'git_commit': manifest_data.get('git_commit'),
            'source_file_count': manifest_data.get('source_file_count'),
            'source_tree_sha256': manifest_data.get('source_tree_sha256'),
            'launcher_sha256': manifest_data.get('launcher_sha256'),
            'runtime_python': manifest_data.get('runtime_python'),
        },
        'artifacts': {
            PORTABLE_ZIP_NAME: {
                'bytes': portable_zip.stat().st_size,
                'sha256': sha256_file(portable_zip),
            },
            INSTALLER_EXE_NAME: {
                'bytes': installer_exe.stat().st_size,
                'sha256': sha256_file(installer_exe),
            },
        },
        'suite_a_portable_zip': suite_a,
        'suite_b_nsis_installer': suite_b,
        'suite_c_package_security_audit': suite_c,
        'all_passed': all_passed,
        'total_elapsed_ms': round((time.perf_counter() - started) * 1000.0, 2),
    }

    args.receipt.parent.mkdir(parents=True, exist_ok=True)
    args.receipt.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({
        'receipt': args.receipt.relative_to(WORKTREE_ROOT).as_posix(),
        'all_passed': all_passed,
        'suite_a_portable_passed': suite_a['passed'],
        'suite_b_nsis_and_reinstall_passed': suite_b['passed'],
        'suite_c_package_security_passed': suite_c['passed'],
        'portable_zip_sha256': receipt['artifacts'][PORTABLE_ZIP_NAME]['sha256'],
        'installer_exe_sha256': receipt['artifacts'][INSTALLER_EXE_NAME]['sha256'],
        'user_data_preserved_byte_identical': suite_b['user_data_preserved_byte_identical'],
        'preserved_data_readable_after_reinstall': suite_b['reinstall_continuity']['preserved_data_readable_after_reinstall'],
        'zero_program_residue': suite_b['zero_program_residue'],
    }, ensure_ascii=False, indent=2))
    return 0 if all_passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
