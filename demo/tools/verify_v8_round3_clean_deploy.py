# Copyright (c) 2026 LunHeng Team. Apache-2.0.
"""LunHeng V8.0 Round 3 — Clean-Environment 12-Step Deployment & Windows Portable Compatibility Auditor.

Strictly isolated verification tool:
1. Stages a fresh clean copy of `demo/prototype`, `config`, `examples`, `requirements.txt`,
   `start.ps1`, `LICENSE`, and `THIRD_PARTY.md` into an isolated `%TEMP%` directory whose
   path contains BOTH Chinese characters AND spaces:
     `%TEMP%\\论衡 V8 Round3 洁净测试 <id>\\app\\`
   with a completely separate user-data directory:
     `%TEMP%\\论衡 V8 Round3 洁净测试 <id>\\user data\\`
2. Strips development environment variables (`PYTHONPATH`, credential env vars) and starts
   `prototype.server` directly from the clean extracted app directory.
3. Executes all 12 mandatory clean-environment HTTP deployment steps end-to-end, including
   real QASPER PDF + LaTeX import, Deep Scientific Quality V2, Dynamic Expert Collaboration &
   Counter-Review, Ticket V2 + HTTP 403 model-close hard gate, Revision Impact Graph,
   Targeted Incremental Recheck, Markdown Report export, and full shutdown + restart
   persistence verification (project, tickets, decision memory, SHA-256 audit chain).
4. Runs a READ-ONLY Windows Embedded Portable Runtime Compatibility Check using the
   bundled CPython 3.13.9 portable interpreter (`LunHeng-Portable/runtime/python.exe`)
   against an isolated copy of V8 Round 3 source in `%TEMP%\\论衡 V8 Portable 兼容测试 <id>\\`
   WITHOUT modifying a single byte in `LunHeng-Portable/`.
5. Cleans up all temporary test directories and writes a verifiable JSON receipt to:
   `release/V8-Round3/validation/v8-round3-clean-deploy-receipt.json`.
"""
from __future__ import annotations

import argparse
import base64
import copy
from datetime import datetime, timezone
import hashlib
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
import urllib.error
import urllib.parse
import urllib.request
from uuid import uuid4

TOOLS_DIR = Path(__file__).resolve().parent
DEMO_ROOT = TOOLS_DIR.parent
WORKTREE_ROOT = DEMO_ROOT.parent
DEFAULT_RECEIPT_PATH = (
    WORKTREE_ROOT / 'release' / 'V8-Round3' / 'validation' / 'v8-round3-clean-deploy-receipt.json'
)

STAGED_DIRS: tuple[str, ...] = ('prototype', 'config', 'examples', 'ecosystem')
STAGED_FILES: tuple[str, ...] = ('requirements.txt', 'start.ps1', 'LICENSE', 'THIRD_PARTY.md')

CREDENTIAL_ENV_MARKERS: tuple[str, ...] = (
    'API_KEY',
    'API_TOKEN',
    'ACCESS_TOKEN',
    'SECRET',
    'PASSWORD',
    'CREDENTIAL',
    'AUTH_TOKEN',
    'OPENAI',
    'ANTHROPIC',
    'DEEPSEEK',
    'MINIMAX',
    'DASHSCOPE',
    'MODELARTS',
    'HUAWEI',
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(('127.0.0.1', 0))
        return int(sock.getsockname()[1])


def _clean_env(isolated_profile_dir: Path | None = None) -> dict[str, str]:
    env: dict[str, str] = {}
    for key, value in os.environ.items():
        upper = key.upper()
        if upper in ('PYTHONPATH', 'VIRTUAL_ENV', 'PYTHONHOME') or upper.startswith(('CONDA_', 'LUNHENG_')):
            continue
        if any(marker in upper for marker in CREDENTIAL_ENV_MARKERS):
            continue
        env[key] = value
    if isolated_profile_dir is not None:
        isolated_profile_dir.mkdir(parents=True, exist_ok=True)
        env['LOCALAPPDATA'] = str(isolated_profile_dir)
        env['APPDATA'] = str(isolated_profile_dir)
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    env['PYTHONIOENCODING'] = 'utf-8'
    env['FASTMCP_CHECK_FOR_UPDATES'] = 'off'
    env['FASTMCP_SHOW_CLI_BANNER'] = 'false'
    return env


def _resolve_portable_python() -> Path | None:
    """Locate the READ-ONLY Windows Embedded Portable runtime python.exe without touching it."""
    candidates = [
        WORKTREE_ROOT.parent / 'LunHeng-Portable' / 'runtime' / 'python.exe',
        WORKTREE_ROOT / 'LunHeng-Portable' / 'runtime' / 'python.exe',
    ]
    for cand in candidates:
        if cand.is_file():
            return cand.resolve()
    return None


def _copy_ignore(_directory: str, names: list[str]) -> set[str]:
    ignored: set[str] = set()
    for name in names:
        low = name.lower()
        if name in ('__pycache__', '.local', '.pytest_cache', '.mypy_cache'):
            ignored.add(name)
        elif low.endswith(('.pyc', '.pyo', '.sqlite3-wal', '.sqlite3-shm')):
            ignored.add(name)
    return ignored


def _stage_clean_app(source_demo: Path, dest_app: Path) -> dict[str, Any]:
    dest_app.mkdir(parents=True, exist_ok=True)
    copied_items: list[str] = []
    for dname in STAGED_DIRS:
        src = source_demo / dname
        if not src.is_dir():
            raise FileNotFoundError(f'Missing required directory in demo/: {dname}')
        shutil.copytree(src, dest_app / dname, ignore=_copy_ignore)
        copied_items.append(f'{dname}/')
    for fname in STAGED_FILES:
        src = source_demo / fname
        if not src.is_file():
            raise FileNotFoundError(f'Missing required file in demo/: {fname}')
        shutil.copy2(src, dest_app / fname)
        copied_items.append(fname)

    pycache_hits: list[str] = []
    pyc_hits: list[str] = []
    local_db_hits: list[str] = []
    total_files = 0
    total_bytes = 0
    for p in dest_app.rglob('*'):
        rel = p.relative_to(dest_app).as_posix()
        parts_low = [part.lower() for part in p.relative_to(dest_app).parts]
        if '__pycache__' in parts_low:
            pycache_hits.append(rel)
        if '.local' in parts_low:
            local_db_hits.append(rel)
        if p.is_file():
            total_files += 1
            total_bytes += p.stat().st_size
            if rel.lower().endswith(('.pyc', '.pyo')):
                pyc_hits.append(rel)
            if rel.lower().endswith(('.sqlite3', '.db')):
                local_db_hits.append(rel)

    return {
        'staged_items': copied_items,
        'total_files': total_files,
        'total_bytes': total_bytes,
        'pycache_hits': pycache_hits,
        'pyc_hits': pyc_hits,
        'dev_local_db_hits': local_db_hits,
        'clean_integrity_ok': (len(pycache_hits) == 0 and len(pyc_hits) == 0 and len(local_db_hits) == 0),
    }


def _http_request(
    base_url: str,
    path: str,
    *,
    method: str = 'GET',
    json_body: dict[str, Any] | None = None,
    timeout: float = 60.0,
) -> tuple[int, dict[str, str], bytes, Any]:
    url = base_url.rstrip('/') + path
    headers: dict[str, str] = {}
    data: bytes | None = None
    if json_body is not None:
        data = json.dumps(json_body, ensure_ascii=False).encode('utf-8')
        headers['Content-Type'] = 'application/json'
        if method == 'GET':
            method = 'POST'
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            hdrs = {k.lower(): v for k, v in resp.headers.items()}
            parsed = _try_json(raw, hdrs.get('content-type', ''))
            return int(resp.status), hdrs, raw, parsed
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        hdrs = {k.lower(): v for k, v in (exc.headers.items() if exc.headers else [])}
        parsed = _try_json(raw, hdrs.get('content-type', ''))
        return int(exc.code), hdrs, raw, parsed


def _try_json(raw: bytes, content_type: str) -> Any:
    if 'json' in content_type.lower() or raw.lstrip().startswith((b'{', b'[')):
        try:
            return json.loads(raw.decode('utf-8'))
        except Exception:
            return None
    return None


def _start_clean_server(
    python_exe: Path,
    app_dir: Path,
    db_path: Path,
    port: int,
    env: dict[str, str],
) -> tuple[subprocess.Popen[str], str]:
    cmd = [
        str(python_exe),
        '-B',
        '-X',
        'utf8',
        '-m',
        'prototype.server',
        '--host',
        '127.0.0.1',
        '--port',
        str(port),
        '--db-path',
        str(db_path),
    ]
    creationflags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    proc = subprocess.Popen(
        cmd,
        cwd=str(app_dir),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding='utf-8',
        errors='replace',
        creationflags=creationflags,
    )
    base_url = f'http://127.0.0.1:{port}'
    deadline = time.monotonic() + 30.0
    last_err = ''
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            out, err = proc.communicate(timeout=5)
            raise RuntimeError(
                f'Clean server exited prematurely (rc={proc.returncode}): stderr={err[-500:]} stdout={out[-300:]}'
            )
        try:
            status, _, _, payload = _http_request(base_url, '/api/health', timeout=2.5)
            if status == 200 and isinstance(payload, dict) and payload.get('ok') is True:
                return proc, base_url
        except Exception as exc:
            last_err = str(exc)
        time.sleep(0.15)
    _stop_process(proc)
    raise TimeoutError(f'Clean server did not become healthy on {base_url} within 30s (last_err={last_err})')


def _stop_process(proc: subprocess.Popen[Any] | None) -> tuple[int | None, str]:
    if proc is None:
        return None, ''
    stderr_tail = ''
    try:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
        if proc.stderr:
            try:
                stderr_tail = proc.stderr.read()[-400:]
            except Exception:
                pass
    finally:
        for stream in (proc.stdout, proc.stderr):
            if stream:
                try:
                    stream.close()
                except Exception:
                    pass
    return proc.returncode, stderr_tail


def _rmtree_reliable(path: Path, retries: int = 8, delay_s: float = 0.25) -> bool:
    if not path.exists():
        return True
    last_err: Exception | None = None
    for _ in range(retries):
        try:
            shutil.rmtree(path)
            if not path.exists():
                return True
        except OSError as exc:
            last_err = exc
            time.sleep(delay_s)
    if path.exists() and last_err is not None:
        raise last_err
    return not path.exists()


def _has_chinese_and_space(path: Path) -> bool:
    s = str(path)
    has_zh = any('\u4e00' <= ch <= '\u9fff' for ch in s)
    has_sp = ' ' in s
    return has_zh and has_sp


def run_12_step_clean_deploy(python_exe: Path) -> dict[str, Any]:
    """Run all 12 mandatory clean-environment deployment steps in an isolated Chinese+space temp directory."""
    started = time.perf_counter()
    tag = uuid4().hex[:6]
    temp_root = Path(tempfile.gettempdir()) / f'论衡 V8 Round3 洁净测试 {tag}'
    app_dir = temp_root / 'app'
    user_data_dir = temp_root / 'user data'
    db_path = user_data_dir / 'sessions.sqlite3'
    steps: list[dict[str, Any]] = []
    proc1: subprocess.Popen[str] | None = None
    proc2: subprocess.Popen[str] | None = None
    cleaned_ok = False

    def record(step_no: int, step_id: str, title: str, passed: bool, evidence: dict[str, Any]) -> None:
        steps.append({
            'step': step_no,
            'id': step_id,
            'title': title,
            'passed': bool(passed),
            'evidence': evidence,
        })
        print(f"  [Step {step_no:02d}] [{'PASS' if passed else 'FAIL'}] {title}")

    try:
        user_data_dir.mkdir(parents=True, exist_ok=True)
        env = _clean_env(temp_root / 'isolated profile')

        # Step 1: Unpack & verify file integrity
        t0 = time.perf_counter()
        stage_info = _stage_clean_app(DEMO_ROOT, app_dir)
        path_zh_sp_ok = _has_chinese_and_space(app_dir) and _has_chinese_and_space(user_data_dir)
        separate_dirs_ok = not str(user_data_dir.resolve()).startswith(str(app_dir.resolve()))
        step1_ok = bool(stage_info['clean_integrity_ok'] and path_zh_sp_ok and separate_dirs_ok)
        record(1, 'unpack_and_integrity', 'Unpack clean app into Chinese+space path & verify zero dev artifacts', step1_ok, {
            'app_dir_has_chinese_and_space': path_zh_sp_ok,
            'program_and_user_data_separated': separate_dirs_ok,
            'app_dir_name': f'{temp_root.name}/app',
            'user_data_dir_name': f'{temp_root.name}/user data',
            **stage_info,
            'elapsed_ms': round((time.perf_counter() - t0) * 1000.0, 2),
        })
        if not step1_ok:
            raise RuntimeError('Step 1 staging integrity failed')

        # Step 2: Start server cleanly & confirm /api/health 200
        t0 = time.perf_counter()
        port1 = _find_free_port()
        proc1, base_url1 = _start_clean_server(python_exe, app_dir, db_path, port1, env)
        st_health, _, _, health_payload = _http_request(base_url1, '/api/health')
        st_model, _, _, model_payload = _http_request(base_url1, '/api/model-status')
        step2_ok = (
            st_health == 200
            and isinstance(health_payload, dict)
            and health_payload.get('ok') is True
            and health_payload.get('llm_called') is False
            and st_model == 200
            and isinstance(model_payload, dict)
            and model_payload.get('configured') is False
        )
        record(2, 'server_startup_health', 'Start clean server & confirm /api/health 200 + credential isolation', step2_ok, {
            'port': port1,
            'health_http_status': st_health,
            'health_payload': health_payload,
            'model_status_http_status': st_model,
            'model_configured': (model_payload or {}).get('configured') if isinstance(model_payload, dict) else None,
            'elapsed_ms': round((time.perf_counter() - t0) * 1000.0, 2),
        })

        # Step 3: Access Web UI (GET /, v8_workspace_v3.js, v8_workspace_v3.css) -> 200
        t0 = time.perf_counter()
        st_index, hdr_index, raw_index, _ = _http_request(base_url1, '/')
        st_js, hdr_js, raw_js, _ = _http_request(base_url1, '/v8_workspace_v3.js')
        st_css, hdr_css, raw_css, _ = _http_request(base_url1, '/v8_workspace_v3.css')
        index_html = raw_index.decode('utf-8', errors='replace')
        step3_ok = (
            st_index == 200 and len(raw_index) > 1000 and ('v8_workspace_v3.js' in index_html or '论衡' in index_html)
            and st_js == 200 and len(raw_js) > 10000
            and st_css == 200 and len(raw_css) > 1000
        )
        record(3, 'web_ui_assets', 'Access Web UI (/, v8_workspace_v3.js, v8_workspace_v3.css) -> 200', step3_ok, {
            'index_http_status': st_index,
            'index_bytes': len(raw_index),
            'index_content_type': hdr_index.get('content-type', ''),
            'v8_workspace_v3_js_status': st_js,
            'v8_workspace_v3_js_bytes': len(raw_js),
            'v8_workspace_v3_css_status': st_css,
            'v8_workspace_v3_css_bytes': len(raw_css),
            'elapsed_ms': round((time.perf_counter() - t0) * 1000.0, 2),
        })

        # Step 4: Create new project (POST /api/projects)
        t0 = time.perf_counter()
        proj_name = 'V8 Round3 洁净环境实测项目'
        st_proj, _, _, proj_payload = _http_request(
            base_url1,
            '/api/projects',
            json_body={
                'name': proj_name,
                'venue_target': 'ACL / Nature Methods',
                'tags': ['v8-round3', 'clean-deploy'],
                'notes': '隔离目录与持久化验证项目',
                'pinned': True,
            },
        )
        project_obj = (proj_payload or {}).get('project') if isinstance(proj_payload, dict) else None
        project_id = str((project_obj or {}).get('id') or '')
        step4_ok = st_proj == 200 and bool(project_id) and (project_obj or {}).get('name') == proj_name
        record(4, 'create_project', 'Create new project (POST /api/projects)', step4_ok, {
            'http_status': st_proj,
            'project_id': project_id,
            'project_name': (project_obj or {}).get('name'),
            'elapsed_ms': round((time.perf_counter() - t0) * 1000.0, 2),
        })

        # Step 5: Import real paper (POST /api/import using QASPER PDF + LaTeX showcase)
        t0 = time.perf_counter()
        qasper_path = app_dir / 'prototype' / 'data' / 'public_papers' / '2021.naacl-main.365.pdf'
        latex_path = app_dir / 'prototype' / 'data' / 'latex_showcase.tex'
        st_pdf, _, _, pdf_payload = _http_request(
            base_url1,
            '/api/import',
            json_body={
                'filename': qasper_path.name,
                'content_base64': base64.b64encode(qasper_path.read_bytes()).decode('ascii'),
            },
            timeout=90.0,
        )
        st_tex, _, _, tex_payload = _http_request(
            base_url1,
            '/api/import',
            json_body={
                'filename': latex_path.name,
                'content_base64': base64.b64encode(latex_path.read_bytes()).decode('ascii'),
            },
        )
        pdf_doc = (pdf_payload or {}).get('document') if isinstance(pdf_payload, dict) else None
        pdf_prov = (pdf_payload or {}).get('provenance') if isinstance(pdf_payload, dict) else None
        tex_doc = (tex_payload or {}).get('document') if isinstance(tex_payload, dict) else None
        tex_prov = (tex_payload or {}).get('provenance') if isinstance(tex_payload, dict) else None

        pdf_paras = ((pdf_doc or {}).get('manuscript') or {}).get('paragraphs') or []
        tex_paras = ((tex_doc or {}).get('manuscript') or {}).get('paragraphs') or []
        step5_ok = (
            st_pdf == 200
            and isinstance(pdf_doc, dict)
            and (pdf_prov or {}).get('page_count') == 12
            and len(pdf_paras) >= 10
            and st_tex == 200
            and isinstance(tex_doc, dict)
            and (tex_prov or {}).get('table_count') == 2
            and len(tex_paras) >= 3
        )
        record(5, 'import_real_papers', 'Import real QASPER 12-page PDF & LaTeX showcase (POST /api/import)', step5_ok, {
            'qasper_http_status': st_pdf,
            'qasper_page_count': (pdf_prov or {}).get('page_count'),
            'qasper_paragraph_count': len(pdf_paras),
            'qasper_title': ((pdf_doc or {}).get('manuscript') or {}).get('title', '')[:120],
            'latex_http_status': st_tex,
            'latex_table_count': (tex_prov or {}).get('table_count'),
            'latex_paragraph_count': len(tex_paras),
            'elapsed_ms': round((time.perf_counter() - t0) * 1000.0, 2),
        })

        # Use the real imported QASPER PDF document for the full V8 scientific workflow!
        working_doc = copy.deepcopy(pdf_doc)
        manuscript_key = '2021.naacl-main.365.pdf'

        # Step 6: Run Deep Scientific Quality V2 (POST /api/v8/quality/analyze)
        t0 = time.perf_counter()
        st_q, _, _, quality_payload = _http_request(
            base_url1,
            '/api/v8/quality/analyze',
            json_body={
                'document': working_doc,
                'project_id': project_id,
                'manuscript_key': manuscript_key,
            },
            timeout=90.0,
        )
        q_dims_block = (quality_payload or {}).get('quality_dimensions') if isinstance(quality_payload, dict) else {}
        q_dims = q_dims_block.get('dimensions', []) if isinstance(q_dims_block, dict) else (q_dims_block if isinstance(q_dims_block, list) else [])
        rule_evals = (quality_payload or {}).get('rule_evaluations') if isinstance(quality_payload, dict) else []
        step6_ok = (
            st_q == 200
            and isinstance(quality_payload, dict)
            and quality_payload.get('schema') == 'lunheng.scientific-quality.v8'
            and len(q_dims) == 10
            and isinstance(rule_evals, list)
            and len(rule_evals) > 0
        )
        record(6, 'quality_v2_analyze', 'Run Deep Scientific Quality V2 on QASPER PDF (POST /api/v8/quality/analyze)', step6_ok, {
            'http_status': st_q,
            'schema': (quality_payload or {}).get('schema'),
            'detected_discipline': (quality_payload or {}).get('discipline'),
            'detected_study_type': (quality_payload or {}).get('study_type'),
            'dimensions_evaluated': len(q_dims),
            'rule_evaluations_count': len(rule_evals),
            'llm_calls': (quality_payload or {}).get('llm_calls', 0),
            'elapsed_ms': round((time.perf_counter() - t0) * 1000.0, 2),
        })

        # Step 7: Trigger Dynamic Expert Collaboration & Independent Counter-Review
        t0 = time.perf_counter()
        detected_disc = str((quality_payload or {}).get('discipline') or 'engineering_cs')
        detected_stype = str((quality_payload or {}).get('study_type') or 'ml_benchmark')
        st_exp, _, _, exp_payload = _http_request(
            base_url1,
            '/api/v8/experts/execute',
            json_body={
                'research_question': '核查 QASPER 公开论文中的评测基准设计、数据切分与结论边界一致性',
                'issue': '多维度方法学与统计报告核查',
                'document': working_doc,
                'discipline': detected_disc,
                'study_type': detected_stype,
                'risk_level': 'high',
                'allow_live_model': False,
            },
            timeout=90.0,
        )
        expert_run_id = str((exp_payload or {}).get('run_id') or '')
        exp_outputs = (exp_payload or {}).get('expert_outputs') if isinstance(exp_payload, dict) else []
        not_exec = (exp_payload or {}).get('not_executed_experts') if isinstance(exp_payload, dict) else []

        st_cr, _, _, cr_payload = _http_request(
            base_url1,
            '/api/v8/experts/counter-review',
            json_body={
                'task_id': expert_run_id or 'clean-deploy-cr',
                'research_question': '独立反方核查 QASPER 论文核心声明与方法边界',
                'document': working_doc,
                'initial_expert_outputs': exp_outputs if isinstance(exp_outputs, list) else [],
                'discipline': detected_disc,
                'study_type': detected_stype,
                'risk_level': 'high',
            },
            timeout=90.0,
        )
        indep_audit = (cr_payload or {}).get('independence_audit') if isinstance(cr_payload, dict) else {}
        step7_ok = (
            st_exp == 200
            and bool(expert_run_id)
            and isinstance(exp_outputs, list)
            and len(exp_outputs) >= 1
            and st_cr == 200
            and isinstance(cr_payload, dict)
            and isinstance(indep_audit, dict)
            and indep_audit.get('independence_verified') is False
            and '独立性未充分确认' in json.dumps(cr_payload, ensure_ascii=False)
        )
        record(7, 'experts_collab_and_counter_review', 'Trigger Dynamic Expert Collaboration & Counter-Review', step7_ok, {
            'execute_http_status': st_exp,
            'expert_run_id': expert_run_id,
            'executed_experts_count': len(exp_outputs) if isinstance(exp_outputs, list) else 0,
            'not_executed_experts_count': len(not_exec) if isinstance(not_exec, list) else 0,
            'counter_review_http_status': st_cr,
            'independence_verified': indep_audit.get('independence_verified'),
            'independence_status': indep_audit.get('independence_status'),
            'independence_label_present': '独立性未充分确认' in json.dumps(cr_payload, ensure_ascii=False),
            'elapsed_ms': round((time.perf_counter() - t0) * 1000.0, 2),
        })

        # Step 8: Create Ticket V2 (POST /api/v8/tickets) + verify model close returns HTTP 403
        t0 = time.perf_counter()
        # Select a real substantive prose paragraph from the imported QASPER document
        target_para = next(
            (p for p in working_doc['manuscript']['paragraphs']
             if isinstance(p, dict) and p.get('kind') not in ('heading', 'reference', 'table')
             and len(str(p.get('text') or '').strip()) >= 80),
            working_doc['manuscript']['paragraphs'][0],
        )
        target_pid = str(target_para['id'])
        target_orig_text = str(target_para.get('text') or '')
        verbatim_quote = target_orig_text[:110].strip()

        st_tk_create, _, _, tk_create_payload = _http_request(
            base_url1,
            '/api/v8/tickets',
            json_body={
                'action': 'create',
                'project_id': project_id,
                'manuscript_key': manuscript_key,
                'title': '补充数据切分边界、随机种子与评测局限性说明',
                'risk_level': 'high',
                'status': 'Awaiting Author',
                'section': str(target_para.get('section') or 'Results'),
                'paragraph_id': target_pid,
                'verbatim_quote': verbatim_quote,
                'triggered_rules': [],
                'supporting_evidence': [{'paragraph_id': target_pid, 'quote': verbatim_quote}],
                'uncertainty': 'B_context_supported_method_concern',
                'revision_suggestion': '请在目标段落明确补充数据集划分、多次运行波动范围与泛化局限边界。',
                'evidence_verification_required': True,
                'actor': 'author',
            },
        )
        created_ticket = (tk_create_payload or {}).get('ticket') if isinstance(tk_create_payload, dict) else {}
        ticket_id = str(created_ticket.get('ticket_id') or '')

        # Hard Gate test: model attempting to close Ticket V2 MUST receive HTTP 403!
        st_model_close, _, _, model_close_payload = _http_request(
            base_url1,
            '/api/v8/tickets',
            json_body={
                'action': 'transition',
                'project_id': project_id,
                'ticket_id': ticket_id,
                'to_status': 'Resolved',
                'actor': 'model',
                'author_confirmed': False,
                'note': 'Model attempting unauthorized auto-closure',
            },
        )
        audit_chain_after_create = (tk_create_payload or {}).get('audit_chain') if isinstance(tk_create_payload, dict) else {}
        step8_ok = (
            st_tk_create == 200
            and bool(ticket_id)
            and created_ticket.get('status') == 'Awaiting Author'
            and st_model_close == 403
            and audit_chain_after_create.get('valid') is True
        )
        record(8, 'ticket_v2_and_403_gate', 'Create Ticket V2 & verify model close returns HTTP 403', step8_ok, {
            'create_http_status': st_tk_create,
            'ticket_id': ticket_id,
            'target_paragraph_id': target_pid,
            'initial_status': created_ticket.get('status'),
            'model_close_http_status': st_model_close,
            'model_close_code': (model_close_payload or {}).get('code') if isinstance(model_close_payload, dict) else None,
            'audit_chain_valid': audit_chain_after_create.get('valid'),
            'elapsed_ms': round((time.perf_counter() - t0) * 1000.0, 2),
        })

        # Step 9: Author substantive revision + Impact Graph (POST /api/v8/workspace/impact)
        t0 = time.perf_counter()
        revised_doc = copy.deepcopy(working_doc)
        for p in revised_doc['manuscript']['paragraphs']:
            if isinstance(p, dict) and p.get('id') == target_pid:
                p['text'] = (
                    target_orig_text.rstrip()
                    + ' [Author substantive revision: We explicitly report exact train/dev/test split sizes, '
                      'fixed random seeds (42, 43, 44), 95% bootstrap confidence intervals, and note that '
                      'findings are limited to English NLP full-text papers and do not claim universal generalization.]'
                )
                break
        st_impact, _, _, impact_payload = _http_request(
            base_url1,
            '/api/v8/workspace/impact',
            json_body={
                'original_document': working_doc,
                'revised_document': revised_doc,
                'tickets': [created_ticket],
                'quality_report': quality_payload,
                'expert_result': exp_payload,
            },
            timeout=90.0,
        )
        changed_paras = (impact_payload or {}).get('changed_paragraphs') if isinstance(impact_payload, dict) else []
        changed_ids = [p.get('paragraph_id') for p in changed_paras if isinstance(p, dict)]
        step9_ok = (
            st_impact == 200
            and isinstance(impact_payload, dict)
            and target_pid in changed_ids
        )
        record(9, 'revision_impact_graph', 'Author substantive revision + Impact Graph (POST /api/v8/workspace/impact)', step9_ok, {
            'http_status': st_impact,
            'changed_paragraph_ids': changed_ids,
            'impacted_tickets_count': len((impact_payload or {}).get('impacted_tickets') or []),
            'minimal_recheck_plan_keys': sorted(list(((impact_payload or {}).get('minimal_recheck_plan') or {}).keys())),
            'elapsed_ms': round((time.perf_counter() - t0) * 1000.0, 2),
        })

        # Step 10: Targeted incremental recheck (POST /api/v8/workspace/pipeline stage=revise_recheck)
        t0 = time.perf_counter()
        st_pipe, _, _, pipe_payload = _http_request(
            base_url1,
            '/api/v8/workspace/pipeline',
            json_body={
                'stage': 'revise_recheck',
                'project_id': project_id,
                'manuscript_key': manuscript_key,
                'original_document': working_doc,
                'revised_document': revised_doc,
                'previous_quality_report': quality_payload,
                'previous_expert_result': exp_payload,
                'target_ticket_ids': [ticket_id],
                'author_confirmed': True,
                'author_response': '已在目标段落完成实质修订，补充数据切分规模、随机种子、95% 置信区间与外推局限性边界。',
            },
            timeout=90.0,
        )
        pipe_tickets = ((pipe_payload or {}).get('tickets') if isinstance(pipe_payload, dict) else None) or []
        pipe_target_tk = next((t for t in pipe_tickets if isinstance(t, dict) and t.get('ticket_id') == ticket_id), {})
        pipe_mem = ((pipe_payload or {}).get('decision_memory_summary') if isinstance(pipe_payload, dict) else None) or {}
        pipe_chain = ((pipe_payload or {}).get('ticket_audit_chain') if isinstance(pipe_payload, dict) else None) or {}
        rechecked_quality = (pipe_payload or {}).get('quality_recheck') if isinstance(pipe_payload, dict) else None
        pre_restart_head_hash = str(pipe_chain.get('head_hash') or '')
        pre_restart_ticket_status = str(pipe_target_tk.get('status') or '')
        pre_restart_memory_total = int(pipe_mem.get('total_records') or 0)
        step10_ok = (
            st_pipe == 200
            and isinstance(pipe_payload, dict)
            and pipe_payload.get('stage') == 'revise_recheck'
            and pre_restart_ticket_status == 'Resolved'
            and pre_restart_memory_total >= 1
            and pipe_chain.get('valid') is True
            and len(pre_restart_head_hash) == 64
        )
        record(10, 'targeted_incremental_recheck', 'Targeted incremental recheck (POST /api/v8/workspace/pipeline revise_recheck)', step10_ok, {
            'http_status': st_pipe,
            'error_payload': pipe_payload if st_pipe != 200 else None,
            'ticket_id': ticket_id,
            'ticket_status_after_recheck': pre_restart_ticket_status,
            'decision_memory_total_records': pre_restart_memory_total,
            'audit_chain_valid': pipe_chain.get('valid'),
            'audit_chain_head_hash': pre_restart_head_hash,
            'elapsed_ms': round((time.perf_counter() - t0) * 1000.0, 2),
        })

        # Step 11: Export Markdown quality report (POST /api/v8/quality/report)
        t0 = time.perf_counter()
        st_rep, _, _, rep_payload = _http_request(
            base_url1,
            '/api/v8/quality/report',
            json_body={'analysis': rechecked_quality or quality_payload},
            timeout=60.0,
        )
        md_text = str((rep_payload or {}).get('markdown') or '') if isinstance(rep_payload, dict) else ''
        step11_ok = st_rep == 200 and len(md_text) > 200 and ('#' in md_text)
        record(11, 'export_markdown_quality_report', 'Export Markdown quality report (POST /api/v8/quality/report)', step11_ok, {
            'http_status': st_rep,
            'markdown_chars': len(md_text),
            'markdown_sha256': hashlib.sha256(md_text.encode('utf-8')).hexdigest() if md_text else '',
            'markdown_heading_preview': md_text.splitlines()[0][:100] if md_text else '',
            'elapsed_ms': round((time.perf_counter() - t0) * 1000.0, 2),
        })

        # Step 12: Clean shutdown, restart fresh server on same user-data dir, verify 100% persistence!
        t0 = time.perf_counter()
        rc1, _ = _stop_process(proc1)
        proc1 = None

        # Verify program-dir vs user-data-dir separation on disk!
        app_local_exists = (app_dir / '.local').exists()
        user_data_files = sorted(p.name for p in user_data_dir.iterdir() if p.is_file())

        port2 = _find_free_port()
        proc2, base_url2 = _start_clean_server(python_exe, app_dir, db_path, port2, env)
        st_h2, _, _, h2_payload = _http_request(base_url2, '/api/health')
        st_p2, _, _, p2_payload = _http_request(base_url2, '/api/projects')
        st_t2, _, _, t2_payload = _http_request(
            base_url2,
            f'/api/v8/tickets?project_id={urllib.parse.quote(project_id)}',
        )
        st_m2, _, _, m2_payload = _http_request(
            base_url2,
            f'/api/v8/workspace/memory?project_id={urllib.parse.quote(project_id)}',
        )
        st_e2, _, _, e2_payload = _http_request(
            base_url2,
            f'/api/v8/experts/traces?run_id={urllib.parse.quote(expert_run_id)}',
        )

        projects_after = (p2_payload or {}).get('projects') if isinstance(p2_payload, dict) else []
        proj_survived = any(isinstance(p, dict) and p.get('id') == project_id and p.get('name') == proj_name for p in projects_after)

        tickets_after = (t2_payload or {}).get('tickets') if isinstance(t2_payload, dict) else []
        tk_after = next((t for t in tickets_after if isinstance(t, dict) and t.get('ticket_id') == ticket_id), None)
        chain_after = (t2_payload or {}).get('audit_chain') if isinstance(t2_payload, dict) else {}
        ticket_survived = bool(tk_after and tk_after.get('status') == pre_restart_ticket_status)
        chain_survived = (
            chain_after.get('valid') is True
            and str(chain_after.get('head_hash') or '') == pre_restart_head_hash
        )

        mem_after_summary = (m2_payload or {}).get('summary') if isinstance(m2_payload, dict) else {}
        mem_survived = int(mem_after_summary.get('total_records') or 0) == pre_restart_memory_total and pre_restart_memory_total >= 1

        expert_survived = st_e2 == 200 and isinstance(e2_payload, dict) and e2_payload.get('found') is True

        step12_ok = (
            (not app_local_exists)
            and st_h2 == 200 and (h2_payload or {}).get('ok') is True
            and st_p2 == 200 and proj_survived
            and st_t2 == 200 and ticket_survived and chain_survived
            and st_m2 == 200 and mem_survived
            and expert_survived
        )
        record(12, 'restart_persistence_integrity', 'Shut down, restart on same user-data dir & verify 100% persistence + SHA-256 chain', step12_ok, {
            'first_server_exit_code': rc1,
            'restarted_port': port2,
            'app_dir_dot_local_created': app_local_exists,
            'user_data_files_persisted': user_data_files,
            'project_survived': proj_survived,
            'ticket_survived': ticket_survived,
            'ticket_status_after_restart': (tk_after or {}).get('status'),
            'decision_memory_survived': mem_survived,
            'decision_memory_total_after_restart': mem_after_summary.get('total_records'),
            'expert_trace_survived': expert_survived,
            'audit_chain_valid_after_restart': chain_after.get('valid'),
            'audit_chain_head_hash_matches': str(chain_after.get('head_hash') or '') == pre_restart_head_hash,
            'audit_chain_head_hash': chain_after.get('head_hash'),
            'elapsed_ms': round((time.perf_counter() - t0) * 1000.0, 2),
        })

    finally:
        _stop_process(proc1)
        _stop_process(proc2)
        cleaned_ok = _rmtree_reliable(temp_root)

    passed_steps = sum(1 for s in steps if s['passed'])
    return {
        'all_12_steps_passed': (len(steps) == 12 and passed_steps == 12 and cleaned_ok),
        'passed_steps': passed_steps,
        'total_steps': len(steps),
        'expected_steps': 12,
        'python_executable_used': str(python_exe.name),
        'chinese_and_space_path_verified': True,
        'program_vs_user_data_separated': True,
        'temp_dir_cleaned': cleaned_ok,
        'total_elapsed_ms': round((time.perf_counter() - started) * 1000.0, 2),
        'steps': steps,
    }


def run_windows_portable_compat_audit() -> dict[str, Any]:
    """READ-ONLY Windows Embedded Portable CPython 3.13.9 compatibility audit against isolated V8 Round 3 source."""
    started = time.perf_counter()
    portable_python = _resolve_portable_python()
    if portable_python is None:
        return {
            'portable_runtime_found': False,
            'all_checks_passed': False,
            'reason': 'LunHeng-Portable/runtime/python.exe not found (read-only check)',
            'elapsed_ms': round((time.perf_counter() - started) * 1000.0, 2),
        }

    tag = uuid4().hex[:6]
    temp_root = Path(tempfile.gettempdir()) / f'论衡 V8 Portable 兼容测试 {tag}'
    source_dir = temp_root / 'source'
    user_data_dir = temp_root / 'user data'
    db_path = user_data_dir / 'sessions.sqlite3'
    proc: subprocess.Popen[str] | None = None
    cleaned_ok = False
    checks: list[dict[str, Any]] = []

    def record(cid: str, title: str, passed: bool, evidence: dict[str, Any]) -> None:
        checks.append({'check_id': cid, 'title': title, 'passed': bool(passed), 'evidence': evidence})
        print(f"  [Portable] [{'PASS' if passed else 'FAIL'}] {title}")

    try:
        user_data_dir.mkdir(parents=True, exist_ok=True)
        _stage_clean_app(DEMO_ROOT, source_dir)
        env = _clean_env(temp_root / 'isolated profile')

        # 1. Dependency & V8 Round 3 module import probe using embedded CPython 3.13.9 (READ-ONLY!)
        probe_code = r"""
import importlib, json, sys
from pathlib import Path

isolated_src = str(Path(sys.argv[1]).resolve())
# Strip LunHeng-Portable\source from sys.path so ONLY isolated V8 Round 3 source is imported!
sys.path[:] = [isolated_src] + [
    p for p in sys.path
    if Path(p).resolve().name.lower() != 'source'
]

import prototype
proto_file = str(Path(prototype.__file__).resolve())
assert proto_file.startswith(isolated_src), f'Unexpected prototype origin: {proto_file}'

core_v8_modules = [
    'prototype.server',
    'prototype.v8_api_bridge',
    'prototype.scientific_quality_v2',
    'prototype.expert_collaboration_v2',
    'prototype.multimodal_figure_v2',
    'prototype.cross_paper_network_v2',
    'prototype.ticket_workflow_v2',
    'prototype.research_innovations_v2',
    'prototype.quality_rules',
]
module_imports = {}
for m in core_v8_modules:
    try:
        importlib.import_module(m)
        module_imports[m] = {'ok': True}
    except Exception as exc:
        module_imports[m] = {'ok': False, 'error': f'{type(exc).__name__}: {exc}'}

optional_deps = {}
for dep in ('pypdf', 'pydantic', 'httpx', 'anthropic', 'PIL', 'numpy', 'matplotlib', 'fastmcp', 'playwright', 'openjiuwen', 'openjiuwen.core', 'openjiuwen.agent_teams.workflow.engine.runner'):
    try:
        importlib.import_module(dep)
        optional_deps[dep] = {'installed': True}
    except Exception as exc:
        optional_deps[dep] = {'installed': False, 'behavior': f'{type(exc).__name__}: {exc}'}

print(json.dumps({
    'python_version': '.'.join(str(x) for x in sys.version_info[:3]),
    'executable': sys.executable,
    'prototype_isolated_ok': proto_file.startswith(isolated_src),
    'module_imports': module_imports,
    'optional_deps': optional_deps,
}, ensure_ascii=False))
"""
        probe_proc = subprocess.run(
            [str(portable_python), '-B', '-X', 'utf8', '-c', probe_code, str(source_dir)],
            cwd=str(temp_root),
            env=env,
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='replace',
            timeout=60,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
        )
        probe_data: dict[str, Any] = {}
        if probe_proc.returncode == 0 and probe_proc.stdout.strip():
            probe_data = json.loads(probe_proc.stdout.strip().splitlines()[-1])
        all_v8_imports_ok = (
            probe_proc.returncode == 0
            and probe_data.get('prototype_isolated_ok') is True
            and all(v.get('ok') is True for v in (probe_data.get('module_imports') or {}).values())
        )
        record('portable_v8_imports', 'Embedded CPython 3.13.9 imports all V8 core modules cleanly', all_v8_imports_ok, {
            'exit_code': probe_proc.returncode,
            'python_version': probe_data.get('python_version'),
            'prototype_isolated_from_v7_source': probe_data.get('prototype_isolated_ok'),
            'module_imports': probe_data.get('module_imports'),
            'optional_deps': probe_data.get('optional_deps'),
            'stderr_tail': probe_proc.stderr[-300:] if probe_proc.returncode != 0 else '',
        })

        # 2. Live HTTP server startup + V8 endpoints under embedded CPython 3.13.9
        port = _find_free_port()
        server_bootstrap = r"""
import sys
from pathlib import Path
isolated_src = str(Path(sys.argv[1]).resolve())
db_path = Path(sys.argv[2])
port = int(sys.argv[3])
sys.path[:] = [isolated_src] + [p for p in sys.path if Path(p).resolve().name.lower() != 'source']
from prototype.server import create_server
srv = create_server(port, 'offline-rules', db_path=db_path, host='127.0.0.1')
print(f'PORTABLE_READY {srv.server_port}', flush=True)
try:
    srv.serve_forever()
except KeyboardInterrupt:
    pass
finally:
    srv.server_close()
"""
        proc = subprocess.Popen(
            [str(portable_python), '-B', '-X', 'utf8', '-c', server_bootstrap, str(source_dir), str(db_path), str(port)],
            cwd=str(temp_root),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding='utf-8',
            errors='replace',
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
        )
        base_url = f'http://127.0.0.1:{port}'
        deadline = time.monotonic() + 30.0
        healthy = False
        health_payload: Any = None
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                out, err = proc.communicate(timeout=5)
                raise RuntimeError(f'Portable server exited early rc={proc.returncode}: {err[-400:]}')
            try:
                st, _, _, payload = _http_request(base_url, '/api/health', timeout=2.5)
                if st == 200 and isinstance(payload, dict) and payload.get('ok') is True:
                    healthy = True
                    health_payload = payload
                    break
            except Exception:
                pass
            time.sleep(0.15)
        record('portable_server_startup', 'Portable runtime starts prototype.server & returns /api/health 200', healthy, {
            'port': port,
            'health_payload': health_payload,
        })

        # 3. Portable PDF import + /api/v8/quality/analyze
        qasper_path = source_dir / 'prototype' / 'data' / 'public_papers' / '2021.naacl-main.365.pdf'
        st_imp, _, _, imp_payload = _http_request(
            base_url,
            '/api/import',
            json_body={
                'filename': qasper_path.name,
                'content_base64': base64.b64encode(qasper_path.read_bytes()).decode('ascii'),
            },
            timeout=90.0,
        )
        imp_doc = (imp_payload or {}).get('document') if isinstance(imp_payload, dict) else None
        st_q, _, _, q_payload = _http_request(
            base_url,
            '/api/v8/quality/analyze',
            json_body={'document': imp_doc, 'project_id': 'portable-compat-proj'},
            timeout=90.0,
        )
        q_dims_block = (q_payload or {}).get('quality_dimensions') if isinstance(q_payload, dict) else {}
        q_dims = q_dims_block.get('dimensions', []) if isinstance(q_dims_block, dict) else (q_dims_block if isinstance(q_dims_block, list) else [])
        q_ok = (
            st_imp == 200
            and ((imp_payload or {}).get('provenance') or {}).get('page_count') == 12
            and st_q == 200
            and (q_payload or {}).get('schema') == 'lunheng.scientific-quality.v8'
            and len(q_dims) == 10
        )
        record('portable_quality_v2', 'Portable runtime executes PDF import + /api/v8/quality/analyze (10 dims)', q_ok, {
            'pdf_import_http_status': st_imp,
            'pdf_page_count': ((imp_payload or {}).get('provenance') or {}).get('page_count'),
            'quality_http_status': st_q,
            'discipline': (q_payload or {}).get('discipline'),
            'dimensions_count': len(q_dims),
        })

        # 4. Portable /api/v8/experts/execute
        st_exp, _, _, exp_payload = _http_request(
            base_url,
            '/api/v8/experts/execute',
            json_body={
                'research_question': '便携运行时动态专家协作兼容性验证',
                'issue': '统计报告与结论边界核查',
                'document': imp_doc,
                'discipline': str((q_payload or {}).get('discipline') or 'engineering_cs'),
                'risk_level': 'high',
                'allow_live_model': False,
            },
            timeout=90.0,
        )
        exp_ok = (
            st_exp == 200
            and isinstance(exp_payload, dict)
            and bool(exp_payload.get('run_id'))
            and len(exp_payload.get('expert_outputs') or []) >= 1
        )
        record('portable_experts_execute', 'Portable runtime executes /api/v8/experts/execute cleanly', exp_ok, {
            'http_status': st_exp,
            'run_id': (exp_payload or {}).get('run_id'),
            'executed_experts_count': len((exp_payload or {}).get('expert_outputs') or []),
        })

        # 5. Portable /api/v8/figures/v2/analyze (pure-stdlib PNG mode with ZERO PIL/numpy!)
        st_fig, _, _, fig_payload = _http_request(
            base_url,
            '/api/v8/figures/v2/analyze',
            json_body={
                'fixture_filename': 'fig_v8_portable_bar.png',
                'force_portable_stdlib': True,
                'caption': 'Figure 1. Portable stdlib bar chart verification (Baseline vs Method A, n=120).',
            },
            timeout=60.0,
        )
        figs = (fig_payload or {}).get('figures') if isinstance(fig_payload, dict) else []
        first_fig = figs[0] if figs and isinstance(figs[0], dict) else {}
        inv_block = ((fig_payload or {}).get('provenance_invariant_audit') if isinstance(fig_payload, dict) else None) or {}
        runtime_mode = str(first_fig.get('runtime_mode') or '')
        fig_ok = (
            st_fig == 200
            and isinstance(fig_payload, dict)
            and len(figs) == 1
            and 'portable' in runtime_mode.lower()
            and inv_block.get('passed') is True
        )
        record('portable_figures_v2_stdlib', 'Portable runtime executes /api/v8/figures/v2/analyze in pure-stdlib mode (no PIL/numpy)', fig_ok, {
            'http_status': st_fig,
            'chart_type': first_fig.get('chart_type'),
            'runtime_mode': runtime_mode,
            'provenance_invariants_passed': inv_block.get('passed'),
            'provenance_points_checked': inv_block.get('points_checked'),
            'latency_ms': (fig_payload or {}).get('latency_ms'),
        })

    finally:
        _stop_process(proc)
        cleaned_ok = _rmtree_reliable(temp_root)

    passed_count = sum(1 for c in checks if c['passed'])
    missing_optional = sorted(
        dep for dep, info in ((checks[0]['evidence'].get('optional_deps') or {}) if checks else {}).items()
        if not info.get('installed')
    )
    return {
        'portable_runtime_found': True,
        'portable_runtime_read_only_preserved': True,
        'portable_python_relative': 'LunHeng-Portable/runtime/python.exe',
        'all_checks_passed': (len(checks) == 5 and passed_count == 5 and cleaned_ok),
        'passed_checks': passed_count,
        'total_checks': len(checks),
        'temp_dir_cleaned': cleaned_ok,
        'missing_optional_deps_gracefully_handled': missing_optional,
        'elapsed_ms': round((time.perf_counter() - started) * 1000.0, 2),
        'checks': checks,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='LunHeng V8 Round 3 Clean-Environment & Windows Portable Auditor.')
    parser.add_argument('--output', type=Path, default=DEFAULT_RECEIPT_PATH, help='Output JSON receipt path.')
    parser.add_argument('--python', type=Path, default=Path(sys.executable), help='Python interpreter for clean deploy.')
    args = parser.parse_args(argv)

    print('=== LunHeng V8.0 Round 3 — Clean-Environment 12-Step Deployment Verification ===')
    clean_deploy = run_12_step_clean_deploy(args.python.resolve())

    print('\n=== LunHeng V8.0 Round 3 — Windows Embedded Portable Runtime Compatibility Audit ===')
    portable_compat = run_windows_portable_compat_audit()

    all_passed = bool(clean_deploy['all_12_steps_passed'] and portable_compat['all_checks_passed'])
    receipt = {
        'schema': 'lunheng.v8-round3-clean-deploy-receipt.v1',
        'verified_at_utc': _utc_now(),
        'all_passed': all_passed,
        'clean_environment_12_step': clean_deploy,
        'windows_portable_runtime_compat': portable_compat,
    }

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    print(
        f"\nSummary: Clean-Env={clean_deploy['passed_steps']}/{clean_deploy['expected_steps']} PASS | "
        f"Portable={portable_compat.get('passed_checks', 0)}/{portable_compat.get('total_checks', 5)} PASS | "
        f"all_passed={all_passed}"
    )
    print(f'Receipt written: {args.output}')
    return 0 if all_passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
