"""Local-only HTTP entry point. No arbitrary file upload or URL fetching."""
from __future__ import annotations

import argparse
import asyncio
import base64
import json
import mimetypes
import sqlite3
import sys
import traceback
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock
from urllib.parse import parse_qs, quote, unquote, urlsplit

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from prototype.engine import review, rebuttal, sample_input, sample_revision
from prototype.engine import validate_input
from prototype.docx_import import DOCX_MIME
from prototype.session_store import SessionStore, valid_session_id
from prototype.jobs import JobManager
from prototype.readiness import missing_assets

PACKAGE = Path(__file__).resolve().parent
WEB = PACKAGE / 'web'
EXAMPLES = {
    'latex-original': (PACKAGE / 'data/latex_showcase.tex', 'application/x-tex'),
    'latex-revised': (PACKAGE / 'data/latex_showcase_revised.tex', 'application/x-tex'),
    'word-original': (PACKAGE.parent / 'examples/XNet_初稿.docx', DOCX_MIME),
    'word-revised': (PACKAGE.parent / 'examples/XNet_修订稿.docx', DOCX_MIME),
    'qasper': (PACKAGE / 'data/public_papers/2021.naacl-main.365.pdf', 'application/pdf'),
    'claim-audit': (PACKAGE.parent / 'examples/数值主张摘录_离线演示.json', 'application/json'),
}
MAX_BODY = 2 * 1024 * 1024
MAX_IMPORT_BODY = 14 * 1024 * 1024
MAX_SESSION_BODY = 5 * 1024 * 1024
DISCARD_BODY_TIMEOUT = 5
SESSION_STORAGE_UNAVAILABLE = '本地会话库暂时不可用，请稍后重试。'


def resolve_static_path(root, request_path):
    path = unquote(urlsplit(request_path).path).replace('\\', '/')
    parts = path.strip('/').split('/')
    if any(p in ('..', '.') or ':' in p or '\x00' in p for p in parts):
        return None
    candidate = (root / (path.lstrip('/') or 'index.html')).resolve()
    return candidate if candidate.is_relative_to(root.resolve()) else None


class Handler(BaseHTTPRequestHandler):
    def handle(self):
        # Legacy semantic tools and new Studio calls share this server's public configuration.
        from prototype.llm_bridge import request_config_path
        token = request_config_path.set(self.server.local_model_config_path)
        try:
            super().handle()
        finally:
            request_config_path.reset(token)

    server_version = 'LunHeng/DEMO-1.0'

    def request_is_local(self):
        # A loopback bind alone does not stop DNS-rebinding reads. Use exact
        # authorities so alternate IP spellings, userinfo and duplicate headers
        # cannot turn an attacker-controlled origin into this local application.
        authorities = {f'127.0.0.1:{self.server.server_port}',
                       f'localhost:{self.server.server_port}'}
        if self.server.server_port == 80:
            authorities.update(('127.0.0.1', 'localhost'))
        hosts = self.headers.get_all('Host', [])
        origins = self.headers.get_all('Origin', [])
        allowed_origins = {'http://' + authority for authority in authorities}
        valid = (len(hosts) == 1 and hosts[0].lower() in authorities
                 and (not origins or (len(origins) == 1 and origins[0] in allowed_origins)))
        try:
            target = urlsplit(self.path)
            if target.scheme or target.netloc:
                valid = (valid and target.scheme == 'http'
                         and target.netloc.lower() in authorities and not target.fragment)
        except ValueError:
            valid = False
        if not valid:
            self._discard_body()
            self.send_payload(403, {'error': '拒绝非本机来源或无效主机的请求'})
        return valid

    def _discard_body(self):
        """Read and drop the request body before refusing the request.

        A client that is still uploading a large body sees WSAECONNABORTED
        when the server closes the socket first. Draining the bytes keeps the
        refusal deterministic instead of intermittently surfacing as a
        transport error in the caller.
        """
        try:
            length = int(self.headers.get('Content-Length', '0'))
        except (TypeError, ValueError):
            return
        # Drain oversized uploads too, using bounded memory and a total time
        # budget so a missing or deliberately slow body cannot hold a worker.
        remaining = max(0, length)
        deadline = time.monotonic() + DISCARD_BODY_TIMEOUT
        previous_timeout = self.connection.gettimeout()
        try:
            while remaining > 0:
                timeout = deadline - time.monotonic()
                if timeout <= 0:
                    break
                self.connection.settimeout(timeout)
                chunk = self.rfile.read1(min(remaining, 65536))
                if not chunk:
                    break
                remaining -= len(chunk)
        except OSError:
            pass  # The client disconnected or did not finish within the budget.
        finally:
            self.connection.settimeout(previous_timeout)

    def send_payload(self, status, payload, *, filename=None):
        data = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        if filename is not None:
            self.send_header('Content-Disposition', "attachment; filename*=UTF-8''" + quote(filename, safe=''))
        try:
            self.end_headers()
            self.wfile.write(data)
        except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):
            pass  # Browser navigated away while a read-only request completed.

    def do_GET(self):
        if not self.request_is_local():
            return
        try:
            return self.handle_get()
        except sqlite3.OperationalError as exc:
            print(f'[lunheng-503] GET {urlsplit(self.path).path} OperationalError: {exc}', file=sys.stderr, flush=True)
            return self.send_payload(503, {'error': SESSION_STORAGE_UNAVAILABLE})
        except (ValueError, TypeError, KeyError):
            return self.send_payload(400, {'error': '查询参数不正确'})
        except RuntimeError as exc:
            print(f'[lunheng-503] GET {urlsplit(self.path).path} RuntimeError: {exc}', file=sys.stderr, flush=True)
            return self.send_payload(503, {'error': '本机模型公开配置无法读取，请检查config/model.json'})
        except Exception:
            traceback.print_exc(file=sys.stderr)
            sys.stderr.flush()
            raise

    def handle_get(self):
        route = urlsplit(self.path).path
        if route == '/api/workflow/status':
            from prototype.jiuwen_swarm import runtime_status
            return self.send_payload(200,runtime_status(refresh=True))
        if route == '/api/workflows':
            return self.send_payload(200,{'runs':self.server.workflow_service.runner.list()})
        if route.startswith('/api/workflows/'):
            return self.send_payload(200,self.server.workflow_service.runner.get(route.rsplit('/',1)[-1]))
        if route == '/api/sample':
            return self.send_payload(200, sample_input())
        if route == '/api/sample-revision':
            return self.send_payload(200, sample_revision())
        if route.startswith('/api/examples/'):
            item = EXAMPLES.get(route.removeprefix('/api/examples/'))
            if item is None:
                return self.send_payload(404, {'error': '找不到这份稿例。'})
            path, media_type = item
            return self.send_file(path, media_type, attachment=True)
        if route == '/api/health':
            missing = missing_assets(WEB)
            health = {'ok': not missing, 'version': 'demo-1.0', 'mode': self.server.audit_mode,
                      'llm_called': False, 'semantic_review': 'computed-facts-and-two-model-stages',
                      'workflow_prewarm_ready': (self.server.audit_mode != 'openjiuwen-workflow' or _PREWARM_STATE['ready'])}
            if missing:
                health.update(error='工作台资源不完整，无法正常打开。', missing=missing)
            return self.send_payload(503 if missing else 200, health)
        if route == '/api/model-status':
            from prototype.model_adapter import model_status
            return self.send_payload(200, model_status())
        if route == '/api/model-config':
            from prototype.llm_bridge import ModelError, detailed_model_status
            try:
                return self.send_payload(200, detailed_model_status(local_path=self.server.local_model_config_path))
            except ModelError as error:
                return self.send_payload(400, {'error': str(error)})
        if route == '/api/experience':
            return self.send_payload(200, self.server.experience_store.snapshot())
        if route == '/api/projects':
            qs = parse_qs(urlsplit(self.path).query)
            active_id = (qs.get('active') or [None])[0]
            include_archived = (qs.get('include_archived') or ['1'])[0] not in ('0', 'false', 'False')
            return self.send_payload(200, self.server.project_store.snapshot(active_project_id=active_id, include_archived=include_archived))
        if route == '/api/agent/tasks':
            return self.send_payload(200, {'tasks': self.server.task_store.list_tasks(limit=30)})
        if route.startswith('/api/agent/tasks/') and '/' not in route.removeprefix('/api/agent/tasks/'):
            task_id = route.removeprefix('/api/agent/tasks/')
            task = self.server.task_store.get_task(task_id)
            if task is None:
                return self.send_payload(404, {'error': '任务不存在'})
            return self.send_payload(200, task)
        if route == '/api/v6/tools':
            from prototype.tool_registry import get_default_registry
            return self.send_payload(200, get_default_registry().export_manifest())
        if route == '/api/v6/agent/runs':
            from prototype.agent_orchestrator_v6 import list_v6_tasks
            qs = parse_qs(urlsplit(self.path).query)
            pid = (qs.get('project_id') or [None])[0] or None
            st = (qs.get('status') or [None])[0] or None
            limit = int((qs.get('limit') or ['40'])[0])
            return self.send_payload(200, {'runs': list_v6_tasks(project_id=pid, status=st, limit=limit, db_path=self.server.task_store.path)})
        if route.startswith('/api/v6/agent/runs/') and '/' not in route.removeprefix('/api/v6/agent/runs/'):
            from prototype.agent_orchestrator_v6 import get_v6_task
            run_id = route.removeprefix('/api/v6/agent/runs/')
            run = get_v6_task(run_id, db_path=self.server.task_store.path)
            if run is None:
                return self.send_payload(404, {'error': '任务运行记录不存在'})
            return self.send_payload(200, run)
        if route == '/api/v6/benchmark/cases':
            from prototype.v6_benchmark_suite import list_frozen_case_summaries
            return self.send_payload(200, list_frozen_case_summaries())
        if route == '/api/v6/benchmark/history':
            qs = parse_qs(urlsplit(self.path).query)
            limit = int((qs.get('limit') or ['30'])[0])
            return self.send_payload(200, {'runs': self.server.v6_benchmark_store.list_runs(limit=limit)})
        if route == '/api/v6/venue-templates':
            from prototype.venue_templates import list_templates
            qs = parse_qs(urlsplit(self.path).query)
            pid = (qs.get('project_id') or [None])[0] or None
            return self.send_payload(200, {'templates': list_templates(project_id=pid, db_path=self.server.project_store.path)})
        if route == '/api/v6/project-context':
            qs = parse_qs(urlsplit(self.path).query)
            pid = (qs.get('project_id') or [''])[0]
            if not pid:
                snap = self.server.project_store.snapshot()
                pid = snap.get('active_project_id') or (snap.get('projects') or [{}])[0].get('id', '')
            if not pid:
                return self.send_payload(400, {'error': '缺少 project_id 参数'})
            overview = self.server.project_context_store.get_project_overview(
                pid, session_store=self.server.session_store, task_db_path=self.server.task_store.path
            )
            return self.send_payload(200, overview)
        if route == '/api/v6/project-timeline':
            qs = parse_qs(urlsplit(self.path).query)
            pid = (qs.get('project_id') or [''])[0]
            if not pid:
                snap = self.server.project_store.snapshot()
                pid = snap.get('active_project_id') or (snap.get('projects') or [{}])[0].get('id', '')
            module_filter = (qs.get('module') or [None])[0] or None
            actor_filter = (qs.get('actor') or [None])[0] or None
            event_type = (qs.get('event_type') or [None])[0] or None
            since = (qs.get('since') or [None])[0] or None
            limit = int((qs.get('limit') or ['80'])[0])
            events = self.server.project_context_store.list_timeline_events(
                pid, module=module_filter, actor=actor_filter, event_type=event_type, since=since, limit=limit
            )
            return self.send_payload(200, {'project_id': pid, 'events': events})
        if route == '/api/v7/project-space/memory':
            # Security hardening (V8 Round 3): HTTP GET must never perform destructive memory deletion (use DELETE).
            return self.send_payload(405, {'error': 'GET 方法禁止执行删除操作；请使用 DELETE /api/v7/project-space/memory 或 GET /api/v7/project-space 查看研究记忆。'})
        if route == '/api/v6/annotations':
            qs = parse_qs(urlsplit(self.path).query)
            pid = (qs.get('project_id') or [''])[0]
            if not pid:
                snap = self.server.project_store.snapshot()
                pid = snap.get('active_project_id') or (snap.get('projects') or [{}])[0].get('id', '')
            mkey = (qs.get('manuscript_key') or [None])[0] or None
            items = self.server.project_context_store.list_annotations(pid, manuscript_key=mkey)
            return self.send_payload(200, {'project_id': pid, 'annotations': items})
        if route == '/api/v6/security-audit':
            from prototype.security_audit import run_security_self_check
            return self.send_payload(200, run_security_self_check())
        if route == '/api/v7/tools':
            from prototype.tool_registry import get_default_registry
            return self.send_payload(200, get_default_registry().export_manifest(include_v7=True))
        if route == '/api/v7/security/audit':
            from prototype.v7_security_compliance import run_v7_security_audit
            return self.send_payload(200, run_v7_security_audit())
        if route == '/api/v7/benchmark/suite':
            from prototype.v7_api_bridge import handle_v7_benchmark_suite_info
            return self.send_payload(200, handle_v7_benchmark_suite_info(self.server.v6_benchmark_store.path))
        if route == '/api/v7/project-space':
            qs = parse_qs(urlsplit(self.path).query)
            pid = (qs.get('project_id') or [''])[0]
            if not pid:
                snap = self.server.project_store.snapshot()
                pid = snap.get('active_project_id') or (snap.get('projects') or [{}])[0].get('id', '')
            if not pid:
                return self.send_payload(400, {'error': '缺少 project_id 参数'})
            return self.send_payload(200, self.server.project_knowledge_store.get_project_knowledge_overview(pid))
        if route == '/api/v8/open-research/provenance':
            from prototype.v8_api_bridge import handle_v8_open_research_provenance
            qs = parse_qs(urlsplit(self.path).query)
            query = {k: v[0] for k, v in qs.items() if v}
            cache_db = self.server.project_store.path.parent / 'open_research_cache.sqlite3'
            return self.send_payload(200, handle_v8_open_research_provenance(query, cache_db_path=cache_db))
        if route == '/api/v8/figures/v2/fixtures':
            from prototype.v8_api_bridge import handle_v8_figures_v2_fixtures
            return self.send_payload(200, handle_v8_figures_v2_fixtures())
        if route == '/api/v8/benchmarks/overview':
            from prototype.v8_api_bridge import handle_v8_benchmarks_overview
            return self.send_payload(200, handle_v8_benchmarks_overview())
        if route == '/api/v8/benchmarks/v3':
            from prototype.v8_api_bridge import handle_v8_benchmarks_v3_get
            return self.send_payload(200, handle_v8_benchmarks_v3_get())
        if route == '/api/v8/quality/rules':
            from prototype.v8_api_bridge import handle_v8_quality_rules_get
            qs = parse_qs(urlsplit(self.path).query)
            query = {k: v[0] for k, v in qs.items() if v}
            return self.send_payload(200, handle_v8_quality_rules_get(query, storage_dir=self.server.project_store.path.parent))
        if route == '/api/v8/quality/rules/versions':
            from prototype.v8_api_bridge import handle_v8_quality_rule_versions
            qs = parse_qs(urlsplit(self.path).query)
            query = {k: v[0] for k, v in qs.items() if v}
            return self.send_payload(200, handle_v8_quality_rule_versions(query, storage_dir=self.server.project_store.path.parent))
        if route == '/api/v8/quality/rules/candidates':
            from prototype.v8_api_bridge import handle_v8_quality_candidates_get
            qs = parse_qs(urlsplit(self.path).query)
            query = {k: v[0] for k, v in qs.items() if v}
            return self.send_payload(200, handle_v8_quality_candidates_get(query, storage_dir=self.server.project_store.path.parent))
        if route == '/api/v8/experts/traces':
            from prototype.v8_api_bridge import handle_v8_experts_traces
            qs = parse_qs(urlsplit(self.path).query)
            query = {k: v[0] for k, v in qs.items() if v}
            return self.send_payload(200, handle_v8_experts_traces(query, storage_dir=self.server.project_store.path.parent))
        if route == '/api/v8/experts/budget':
            from prototype.v8_api_bridge import handle_v8_experts_budget
            qs = parse_qs(urlsplit(self.path).query)
            query = {k: v[0] for k, v in qs.items() if v}
            return self.send_payload(200, handle_v8_experts_budget(query, storage_dir=self.server.project_store.path.parent))
        if route == '/api/v8/tickets':
            from prototype.v8_api_bridge import handle_v8_tickets_get
            qs = parse_qs(urlsplit(self.path).query)
            query = {k: v[0] for k, v in qs.items() if v}
            return self.send_payload(200, handle_v8_tickets_get(query, storage_dir=self.server.project_store.path.parent))
        if route == '/api/v8/workspace/memory':
            from prototype.v8_api_bridge import handle_v8_workspace_memory_get
            qs = parse_qs(urlsplit(self.path).query)
            query = {k: v[0] for k, v in qs.items() if v}
            return self.send_payload(200, handle_v8_workspace_memory_get(query, storage_dir=self.server.project_store.path.parent))
        if route == '/api/v8/workspace/public-papers':
            from prototype.v8_api_bridge import handle_v8_workspace_public_papers
            qs = parse_qs(urlsplit(self.path).query)
            query = {k: v[0] for k, v in qs.items() if v}
            return self.send_payload(200, handle_v8_workspace_public_papers(query))
        if route == '/api/v8/trace/demo-sessions':
            from prototype.v8_api_bridge import handle_v8_trace_demo_sessions
            qs = parse_qs(urlsplit(self.path).query)
            query = {k: v[0] for k, v in qs.items() if v}
            return self.send_payload(200, handle_v8_trace_demo_sessions(query, storage_dir=self.server.project_store.path.parent))
        if route == '/api/v8/tasks':
            from prototype.v8_api_bridge import handle_v8_tasks_get
            qs = parse_qs(urlsplit(self.path).query)
            query = {k: v[0] for k, v in qs.items() if v}
            try:
                return self.send_payload(200, handle_v8_tasks_get(query, storage_dir=self.server.project_store.path.parent))
            except KeyError as exc:
                return self.send_payload(404, {'error': str(exc), 'code': 'task_not_found'})
        if route == '/api/v8/tasks/followups':
            from prototype.v8_api_bridge import handle_v8_tasks_followups
            qs = parse_qs(urlsplit(self.path).query)
            query = {k: v[0] for k, v in qs.items() if v}
            return self.send_payload(200, handle_v8_tasks_followups(query, storage_dir=self.server.project_store.path.parent))
        if route == '/api/v8/tasks/experience':
            from prototype.v8_api_bridge import handle_v8_tasks_experience_get
            qs = parse_qs(urlsplit(self.path).query)
            query = {k: v[0] for k, v in qs.items() if v}
            return self.send_payload(200, handle_v8_tasks_experience_get(query, storage_dir=self.server.project_store.path.parent))
        if route == '/api/v8/model-resilience':
            from prototype.v8_api_bridge import handle_v8_model_resilience_get
            return self.send_payload(200, handle_v8_model_resilience_get())
        if route == '/api/v8/benchmarks/v4':
            from prototype.v8_api_bridge import handle_v8_benchmarks_v4_get
            return self.send_payload(200, handle_v8_benchmarks_v4_get())
        if route == '/api/fixtures':
            from prototype.ecosystem_telemetry import list_fixtures
            return self.send_payload(200, {'fixtures': list_fixtures()})
        if route == '/api/benchmark-telemetry':
            from prototype.benchmark_panel import build_benchmark_telemetry
            return self.send_payload(200, build_benchmark_telemetry())
        if route == '/api/ecosystem-telemetry':
            from prototype.ecosystem_telemetry import build_ecosystem_telemetry
            from prototype.jiuwen_swarm import _python as ws_python
            try:
                interp = ws_python(getattr(self.server.agentic_swarm_runner, 'python_executable', None))
                ws_avail = bool(interp and interp.is_file())
                ws_ver = '0.2.7'
                if ws_avail:
                    site = interp.parent.parent / 'Lib' / 'site-packages'
                    if site.is_dir():
                        for dist in site.glob('workswarm-*.dist-info'):
                            ws_ver = dist.name.removeprefix('workswarm-').removesuffix('.dist-info') or ws_ver
                            break
                ws_status = {'available': ws_avail, 'workswarm_version': ws_ver}
            except Exception:
                ws_status = {'available': False}
            return self.send_payload(200, build_ecosystem_telemetry(
                experience_store=self.server.experience_store,
                workswarm_status=ws_status,
            ))
        if route == '/api/agentic-workflows':
            try:
                return self.send_payload(200, {'runs': self.server.agentic_swarm_runner.list(), 'available': True})
            except RuntimeError as exc:
                return self.send_payload(200, {'runs': [], 'available': False, 'reason': str(exc)})
        if route.startswith('/api/agentic-workflows/'):
            try:
                return self.send_payload(200, self.server.agentic_swarm_runner.get(route.rsplit('/', 1)[-1]))
            except ValueError as error:
                return self.send_payload(400, {'error': str(error)})
            except RuntimeError as error:
                return self.send_payload(503, {'error': str(error)})
        if route == '/api/dossier':
            from prototype.dossier import build_dossier
            return self.send_payload(200, build_dossier(self.server.session_store))
        if route == '/api/sessions':
            return self.send_payload(200, {'sessions': self.server.session_store.list()})
        if route.startswith('/api/sessions/'):
            from prototype.audit_io import audit_filename, export_saved_audit
            parts = route.removeprefix('/api/sessions/').split('/')
            download = len(parts) == 2 and parts[1] == 'audit'
            if len(parts) != 1 and not download:
                return self.send_payload(404, {'error': '接口不存在'})
            sid = parts[0]
            if not valid_session_id(sid):
                return self.send_payload(400, {'error': '会话ID格式不正确'})
            try:
                store = self.server.session_store
                result = export_saved_audit(store, sid) if download else store.get(sid)
            except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
                return self.send_payload(400, {'error': '保存的会话未通过完整性校验，请导入有效的审计包。'})
            if result is None:
                return self.send_payload(404, {'error': '会话不存在'})
            return self.send_payload(200, result, filename=audit_filename(result, sid) if download else None)
        if route.startswith('/api/jobs/'):
            result = self.server.jobs.get(route.rsplit('/', 1)[-1])
            return self.send_payload(200 if result else 404, result or {'error': '任务不存在或已过期'})
        path = resolve_static_path(WEB, self.path)
        if path is None:
            return self.send_payload(404, {'error': '资源不存在'})
        media_type = mimetypes.guess_type(path.name)[0] or 'application/octet-stream'
        if path.suffix in ('.html', '.js', '.css'):
            media_type += '; charset=utf-8'
        return self.send_file(path, media_type)

    def send_file(self, path, media_type, *, attachment=False):
        if not path.is_file():
            return self.send_payload(404, {'error': '本机缺少这份稿例文件。' if attachment else '资源不存在'})
        try:
            data = path.read_bytes()
        except OSError:
            return self.send_payload(503, {'error': '暂时无法读取本机文件。'})
        self.send_response(200)
        self.send_header('Content-Type', media_type)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('X-Content-Type-Options', 'nosniff')
        if attachment:
            self.send_header('Content-Disposition', "attachment; filename*=UTF-8''" + quote(path.name))
            self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    def do_DELETE(self):
        if not self.request_is_local():
            return
        route = urlsplit(self.path).path
        if route.startswith('/api/experience/') and '/' not in route.removeprefix('/api/experience/'):
            exp_id = route.removeprefix('/api/experience/')
            if not exp_id:
                return self.send_payload(400, {'error': '经验编号无效'})
            deleted = self.server.experience_store.delete_experience(exp_id)
            if not deleted:
                return self.send_payload(404, {'error': '经验条目不存在'})
            return self.send_payload(200, {'id': exp_id, 'deleted': True, **self.server.experience_store.snapshot()})
        if route == '/api/v7/project-space/memory':
            qs = parse_qs(urlsplit(self.path).query)
            pid = (qs.get('project_id') or [''])[0]
            mem_id = (qs.get('memory_id') or [''])[0]
            try:
                length = int(self.headers.get('Content-Length', '0'))
            except (TypeError, ValueError):
                length = 0
            if 0 < length <= 65536:
                try:
                    body = json.loads(self.rfile.read(length))
                    if isinstance(body, dict):
                        pid = pid or str(body.get('project_id') or '')
                        mem_id = mem_id or str(body.get('memory_id') or '')
                except Exception:
                    pass
            elif length > 65536:
                self._discard_body()
            if not pid or not mem_id:
                return self.send_payload(400, {'error': '删除研究记忆需提供 project_id 与 memory_id'})
            deleted = self.server.project_knowledge_store.delete_memory(pid, mem_id)
            if not deleted:
                return self.send_payload(404, {'error': '研究记忆条目不存在或不属于当前项目'})
            return self.send_payload(200, {'deleted': True, 'project_id': pid, 'memory_id': mem_id})
        if route == '/api/v6/annotations':
            qs = parse_qs(urlsplit(self.path).query)
            pid = (qs.get('project_id') or [''])[0]
            ann_id = (qs.get('annotation_id') or [''])[0]
            try:
                length = int(self.headers.get('Content-Length', '0'))
            except (TypeError, ValueError):
                length = 0
            if 0 < length <= 65536:
                try:
                    body = json.loads(self.rfile.read(length))
                    if isinstance(body, dict):
                        pid = pid or str(body.get('project_id') or '')
                        ann_id = ann_id or str(body.get('annotation_id') or '')
                except Exception:
                    pass
            elif length > 65536:
                self._discard_body()
            if not pid or not ann_id:
                return self.send_payload(400, {'error': '删除批注需提供 project_id 与 annotation_id'})
            deleted = self.server.project_context_store.delete_annotation(pid, ann_id)
            if not deleted:
                return self.send_payload(404, {'error': '批注不存在或不属于当前项目'})
            return self.send_payload(200, {'deleted': True, 'project_id': pid, 'annotation_id': ann_id})
        if route.startswith('/api/projects/') and '/' not in route.removeprefix('/api/projects/'):
            pid = route.removeprefix('/api/projects/')
            if not pid:
                return self.send_payload(400, {'error': '项目编号无效'})
            deleted = self.server.project_store.delete_project(pid)
            if not deleted:
                return self.send_payload(404, {'error': '科研项目不存在'})
            return self.send_payload(200, {'id': pid, 'deleted': True, **self.server.project_store.snapshot()})
        if not route.startswith('/api/sessions/') or '/' in route.removeprefix('/api/sessions/'):
            self._discard_body()
            return self.send_payload(404, {'error': '接口不存在'})
        sid = route.removeprefix('/api/sessions/')
        if not valid_session_id(sid):
            self._discard_body()
            return self.send_payload(400, {'error': '会话ID格式不正确'})
        if self.headers.get('Content-Length', '0') != '0' or self.headers.get('Transfer-Encoding'):
            self._discard_body()
            return self.send_payload(400, {'error': '删除单条保存记录无需请求正文。'})
        try:
            deleted = self.server.session_store.delete(sid)
        except sqlite3.OperationalError:
            return self.send_payload(503, {'error': SESSION_STORAGE_UNAVAILABLE})
        if not deleted:
            return self.send_payload(404, {'error': '会话不存在'})
        return self.send_payload(200, {'id': sid, 'deleted': True})

    def do_POST(self):
        if not self.request_is_local():
            return
        route = urlsplit(self.path).path
        if route not in ('/api/review', '/api/rebuttal', '/api/import', '/api/experiment', '/api/references', '/api/semantic', '/api/claim-extraction', '/api/numeric-evidence', '/api/recheck-changes', '/api/sessions', '/api/triage','/api/scope','/api/import-audit','/api/revision','/api/counterevidence-preview','/api/counterevidence','/api/expert-panel','/api/workflow/start','/api/workflow/respond','/api/report','/api/insights','/api/evidence-chain','/api/workspace-assistant','/api/archive-search','/api/model-config','/api/model-test','/api/agent/investigate','/api/agentic-workflow/start','/api/agentic-workflow/respond','/api/experience','/api/experience/evolve','/api/experience/decision','/api/evolution/ab-evaluate','/api/load-fixture','/api/rail-sandbox','/api/connector-sandbox','/api/rebuttal-draft','/api/sandbox-patch-recheck','/api/swarm-debate-matrix','/api/sessions/compare','/api/projects','/api/projects/update','/api/projects/link','/api/projects/unlink','/api/projects/checklist','/api/submission-readiness','/api/agent/plan','/api/agent/plan-execute','/api/agent/tasks/resume','/api/agent/tasks/cancel','/api/agent/command-route','/api/consistency-network','/api/v6/evidence-intelligence','/api/v6/evidence-invalidation','/api/v6/agent/runs','/api/v6/agent/runs/resume','/api/v6/agent/runs/replan','/api/v6/agent/runs/cancel','/api/v6/benchmark/run','/api/v6/benchmark/compare','/api/v6/venue-templates','/api/v6/venue-gap-analysis','/api/v6/project-timeline','/api/v6/annotations','/api/v6/prompt-injection-scan','/api/v7/figures/analyze','/api/v7/cross-paper/verify','/api/v7/deep-quality','/api/v7/project-space/assets','/api/v7/project-space/cross-check','/api/v7/project-space/memory','/api/v7/benchmark/run','/api/v8/open-research/fetch','/api/v8/figures/v2/analyze','/api/v8/evidence-network/v2','/api/v8/benchmarks/run','/api/v8/benchmarks/v3','/api/v8/benchmarks/v4','/api/v8/quality/analyze','/api/v8/quality/report','/api/v8/quality/rules','/api/v8/quality/rules/candidates','/api/v8/quality/evidence','/api/v8/quality/recheck','/api/v8/experts/route','/api/v8/experts/execute','/api/v8/experts/counter-review','/api/v8/experts/adjudicate','/api/v8/tickets','/api/v8/workspace/memory','/api/v8/workspace/impact','/api/v8/workspace/readiness','/api/v8/workspace/explain','/api/v8/workspace/pipeline','/api/v8/trace/explorer','/api/v8/trace/judgment-panel','/api/v8/trace/efficiency','/api/v8/trace/demo-12act','/api/v8/tasks','/api/v8/tasks/experience/rollback','/api/v8/model-resilience'):
            self._discard_body()
            return self.send_payload(404, {'error': '接口不存在'})
        try:
            length = int(self.headers.get('Content-Length', '0'))
            limit = MAX_IMPORT_BODY if route in ('/api/import','/api/scope','/api/v7/figures/analyze','/api/v8/figures/v2/analyze') else (MAX_SESSION_BODY if route in ('/api/sessions','/api/import-audit') else MAX_BODY)
            if route in ('/api/revision','/api/recheck-changes','/api/counterevidence-preview','/api/counterevidence','/api/v6/evidence-invalidation','/api/v7/project-space/cross-check','/api/v8/quality/recheck','/api/v8/workspace/impact','/api/v8/workspace/pipeline','/api/v8/trace/explorer','/api/v8/trace/efficiency','/api/v8/tasks'):
                limit = 9 * 1024 * 1024  # Two independently validated snapshots, each at most 4 MiB.
            if route in ('/api/workflow/start','/api/workflow/respond','/api/agentic-workflow/start','/api/agentic-workflow/respond','/api/report','/api/numeric-evidence','/api/insights','/api/evidence-chain','/api/workspace-assistant','/api/agent/investigate','/api/rebuttal-draft','/api/sandbox-patch-recheck','/api/swarm-debate-matrix','/api/sessions/compare','/api/submission-readiness','/api/agent/plan','/api/agent/plan-execute','/api/agent/tasks/resume','/api/consistency-network','/api/v6/evidence-intelligence','/api/v6/agent/runs','/api/v6/agent/runs/resume','/api/v6/agent/runs/replan','/api/v6/venue-gap-analysis','/api/v6/prompt-injection-scan','/api/v7/cross-paper/verify','/api/v7/deep-quality','/api/v7/project-space/assets','/api/v7/project-space/memory','/api/v7/benchmark/run','/api/v8/open-research/fetch','/api/v8/evidence-network/v2','/api/v8/benchmarks/run','/api/v8/benchmarks/v3','/api/v8/benchmarks/v4','/api/v8/quality/analyze','/api/v8/quality/report','/api/v8/quality/rules','/api/v8/quality/rules/candidates','/api/v8/quality/evidence','/api/v8/experts/route','/api/v8/experts/execute','/api/v8/experts/counter-review','/api/v8/experts/adjudicate','/api/v8/tickets','/api/v8/workspace/memory','/api/v8/workspace/readiness','/api/v8/workspace/explain','/api/v8/trace/judgment-panel','/api/v8/trace/demo-12act','/api/v8/tasks/experience/rollback','/api/v8/model-resilience'):
                limit = MAX_SESSION_BODY
            if route == '/api/archive-search':
                limit = 4096
            if not 0 < length <= limit:
                self._discard_body()
                return self.send_payload(413, {'error': '请求正文为空或超过接口大小限制'})
            if self.headers.get_content_type() != 'application/json':
                self._discard_body()
                return self.send_payload(415, {'error': '请使用 application/json'})
            data = json.loads(self.rfile.read(length), parse_constant=lambda x: (_ for _ in ()).throw(ValueError('不接受非有限 JSON 数值')))
            if not isinstance(data, dict):
                raise ValueError('请求必须为 JSON 对象')
            if route in ('/api/workflow/start','/api/workflow/respond'):
                return self.send_payload(202,self.server.workflow_service.submit(self.server.jobs,route.rsplit('/',1)[-1],data))
            if route == '/api/model-config':
                from prototype.key_store import KeyStoreError, clear_api_key, set_api_key
                from prototype.llm_bridge import ModelError, detailed_model_status, normalize_model_config, save_local_model_config
                public_fields = {k: v for k, v in data.items() if k not in ('api_key', 'clear_key', 'reuse_key_for')}
                path = self.server.local_model_config_path
                key = data.get('api_key')
                clear = data.get('clear_key', False)
                if type(clear) is not bool or (key is not None and (not isinstance(key, str) or not 0 < len(key.strip()) <= 2048 or clear)):
                    raise ValueError('请输入有效的新密钥，或单独选择清除密钥。')
                try:
                    with self.server.model_settings_lock:
                        current = detailed_model_status(local_path=path)
                        old_config = normalize_model_config(local_path=path)
                        config = normalize_model_config({**old_config, **public_fields})
                        reuse = current['configured'] and (current['environment_key'] or (not clear and not key))
                        if config['base_url'] != current['base_url'] and reuse and data.get('reuse_key_for') != config['base_url']:
                            raise ValueError('切换服务地址前，请明确确认现有凭据适用于新地址，或提供新服务的密钥。')
                        had_override = path.is_file()
                        if public_fields:
                            save_local_model_config(config, local_path=path)
                        try:
                            if clear:
                                clear_api_key()
                            elif key:
                                set_api_key(key)
                        except (OSError, KeyStoreError):
                            if public_fields:
                                if had_override:
                                    save_local_model_config(old_config, local_path=path)
                                else:
                                    path.unlink(missing_ok=True)
                            raise
                        status = detailed_model_status(local_path=path)
                except (ModelError, KeyStoreError) as exc:
                    return self.send_payload(400, {'error': str(exc)})
                return self.send_payload(200, status)
            if route == '/api/model-test':
                from prototype.llm_bridge import ModelError, detailed_model_status, normalize_model_config, test_model_connection
                from prototype.key_store import KeyStoreError, get_api_key
                cfg_override = {k: v for k, v in data.items() if k not in ('api_key', 'reuse_key_for')} or None
                api_key = data.get('api_key') if isinstance(data.get('api_key'), str) and data['api_key'].strip() else None
                try:
                    with self.server.model_settings_lock:
                        path = self.server.local_model_config_path
                        current = detailed_model_status(local_path=path)
                        cfg = normalize_model_config(cfg_override, local_path=path)
                        if not api_key and current['configured'] and cfg['base_url'] != current['base_url'] and data.get('reuse_key_for') != cfg['base_url']:
                            raise ValueError('测试新服务前，请确认凭据目的地或单独输入该服务的密钥。')
                        if not api_key:
                            api_key = get_api_key() or ''
                    result = test_model_connection(cfg, api_key=api_key)
                except KeyStoreError:
                    return self.send_payload(400, {'error': '本地模型凭据不可用。'})
                except ModelError as exc:
                    return self.send_payload(400, {'ok': False, 'code': exc.code, 'error': str(exc), 'diagnostic': exc.diagnostic})
                return self.send_payload(200, result)
            if route == '/api/agent/investigate':
                from prototype.jiuwen_investigator import investigate_workspace
                from prototype.llm_bridge import normalize_model_config
                from prototype.key_store import KeyStoreError, get_api_key
                from prototype.session_store import SessionStore
                if 'session' not in data or 'prompt' not in data:
                    raise ValueError('调查请求须提供 session 与 prompt')
                session = SessionStore.validate_payload(data['session'])
                allow_model = data.get('allow_model', False)
                if type(allow_model) is not bool:
                    raise ValueError('模型授权须为明确布尔值。')
                finding_id = data.get('finding_id') if isinstance(data.get('finding_id'), str) else None
                cfg, key = None, ''
                if allow_model:
                    with self.server.model_settings_lock:
                        cfg = normalize_model_config(local_path=self.server.local_model_config_path)
                        try:
                            key = get_api_key() or ''
                        except KeyStoreError:
                            return self.send_payload(409, {'error': '模型凭据暂不可读取，请检查配置或使用本机调查。'})
                result = investigate_workspace(
                    data['prompt'],
                    session,
                    finding_id=finding_id,
                    allow_model=allow_model,
                    experience_store=self.server.experience_store,
                    config=cfg,
                    api_key=key,
                )
                result['investigation_id'] = self.server.experience_store.record_investigation(
                    session['review']['integrity']['chain_head'], result['rail_audit'])
                return self.send_payload(200, result)
            if route == '/api/agentic-workflow/start':
                from prototype.key_store import KeyStoreError, get_api_key
                from prototype.llm_bridge import normalize_model_config
                from prototype.provenance import validate_provenance
                doc = data.get('input')
                validate_input(doc)
                provenance = data.get('provenance')
                validate_provenance(doc, provenance)
                mock_mode = data.get('mock_mode', False)
                token_budget = data.get('token_budget', 24000)
                if type(mock_mode) is not bool or type(token_budget) is not int or not 2000 <= token_budget <= 100000:
                    raise ValueError('双轨蜂群需要明确运行模式与 2000—100000 的整数预算。')
                if not mock_mode:
                    if data.get('consent') is not True:
                        raise ValueError('启动联网双轨协同蜂群前，须由作者明确勾选模型授权同意。')
                    with self.server.model_settings_lock:
                        cfg = normalize_model_config(local_path=self.server.local_model_config_path)
                        try:
                            key = get_api_key()
                        except KeyStoreError:
                            return self.send_payload(409, {'error': '模型凭据暂不可读取。'})
                    if not key:
                        return self.send_payload(409, {'error': '尚未配置模型密钥；可在设置页配置，或改用离线夹具模式体验蜂群机制。'})
                else:
                    cfg, key = None, None
                return self.send_payload(202, self.server.jobs.submit(
                    lambda: self.server.agentic_swarm_runner.start(
                        doc, provenance=provenance, model_config=cfg, api_key=key,
                        token_budget=token_budget, mock_mode=mock_mode,
                    )
                ))
            if route == '/api/agentic-workflow/respond':
                from prototype.provenance import validate_provenance
                run_id = data.get('run_id')
                cid = data.get('correlation_id')
                resp_text = data.get('response')
                if not isinstance(run_id, str) or not isinstance(cid, str) or not isinstance(resp_text, str) or not resp_text.strip():
                    raise ValueError('双轨蜂群作者回应字段不完整')
                rev_doc = data.get('input')
                prov = data.get('provenance')
                if rev_doc is not None:
                    validate_input(rev_doc)
                    validate_provenance(rev_doc, prov)
                # Author response resumes the persisted WAL. Paid blind review is complete.
                # This operation never supplies external credentials to the child process.
                return self.send_payload(202, self.server.jobs.submit(
                    lambda: self.server.agentic_swarm_runner.resume(
                        run_id, cid, resp_text, document=rev_doc, provenance=prov
                    )
                ))
            if route == '/api/experience':
                exp = self.server.experience_store.add_experience(
                    data.get('category', ''),
                    data.get('title', ''),
                    data.get('pattern_text', ''),
                    data.get('guidance', ''),
                    source_finding_id=data.get('source_finding_id'),
                )
                return self.send_payload(200, {'experience': exp, **self.server.experience_store.snapshot()})
            if route == '/api/experience/evolve':
                from prototype.audit_experience import generate_evolution_proposal
                receipt = data.get('investigation_id')
                if receipt is not None and not isinstance(receipt, str):
                    raise ValueError('调查记录编号无效。')
                rail_stats = self.server.experience_store.investigation_counters(receipt) if receipt else {}
                prop = generate_evolution_proposal(self.server.experience_store, rail_stats=rail_stats)
                return self.send_payload(200, {'proposal': prop, **self.server.experience_store.snapshot()})
            if route == '/api/experience/decision':
                prop = self.server.experience_store.decide_proposal(
                    data.get('proposal_id', ''),
                    data.get('decision', ''),
                )
                return self.send_payload(200, {'proposal': prop, **self.server.experience_store.snapshot()})
            if route == '/api/evolution/ab-evaluate':
                from prototype.evolution_arena import run_evolution_ab_gate
                return self.send_payload(
                    200,
                    run_evolution_ab_gate(data, experience_store=self.server.experience_store),
                )
            if route == '/api/load-fixture':
                from prototype.ecosystem_telemetry import load_built_in_fixture
                return self.send_payload(200, load_built_in_fixture(data.get('fixture_id', '')))
            if route == '/api/rail-sandbox':
                from prototype.ecosystem_telemetry import run_rail_sandbox_probe
                return self.send_payload(200, run_rail_sandbox_probe(data))
            if route == '/api/connector-sandbox':
                from prototype.connector_probe import run_connector_sandbox
                return self.send_payload(200, run_connector_sandbox(data))
            if route == '/api/rebuttal-draft':
                from prototype.rebuttal_composer import compose_rebuttal_letter
                return self.send_payload(200, compose_rebuttal_letter(
                    data.get('review') if isinstance(data.get('review'), dict) else {},
                    data.get('document'),
                    revision=data.get('revision'),
                    author_note=data.get('author_note', ''),
                    style=data.get('style', 'academic_zh'),
                ))
            if route == '/api/sandbox-patch-recheck':
                from prototype.patch_workbench import run_sandbox_patch_recheck
                if not isinstance(data.get('document'), dict):
                    raise ValueError('沙盒试修请求必须提供 document 对象')
                return self.send_payload(200, run_sandbox_patch_recheck(
                    data['document'],
                    data.get('edits') if isinstance(data.get('edits'), list) else [],
                    baseline_review=data.get('baseline_review'),
                ))
            if route == '/api/swarm-debate-matrix':
                from prototype.debate_matrix import analyze_swarm_debate
                return self.send_payload(200, analyze_swarm_debate(data))
            if route == '/api/sessions/compare':
                from prototype.version_compare import compare_sessions_request
                return self.send_payload(200, compare_sessions_request(self.server.session_store, data))
            if route == '/api/projects':
                project = self.server.project_store.create_project(
                    data.get('name', ''),
                    venue_target=data.get('venue_target', ''),
                    tags=data.get('tags'),
                    notes=data.get('notes', ''),
                    pinned=bool(data.get('pinned', False)),
                )
                return self.send_payload(200, {'project': project, **self.server.project_store.snapshot(active_project_id=project['id'])})
            if route == '/api/projects/update':
                pid = data.get('project_id', '')
                patch = {k: v for k, v in data.items() if k != 'project_id'}
                project = self.server.project_store.update_project(pid, **patch)
                return self.send_payload(200, {'project': project, **self.server.project_store.snapshot(active_project_id=project['id'])})
            if route == '/api/projects/link':
                pid = data.get('project_id', '')
                link = self.server.project_store.link_session(
                    pid,
                    data.get('session_id', ''),
                    manuscript_title=data.get('manuscript_title', ''),
                    role_label=data.get('role_label', 'primary'),
                )
                return self.send_payload(200, {'link': link, **self.server.project_store.snapshot(active_project_id=pid)})
            if route == '/api/projects/unlink':
                pid = data.get('project_id', '')
                unlinked = self.server.project_store.unlink_session(pid, data.get('session_id', ''))
                return self.send_payload(200, {'unlinked': unlinked, **self.server.project_store.snapshot(active_project_id=pid)})
            if route == '/api/projects/checklist':
                action = str(data.get('action') or '').strip().lower()
                if action == 'add':
                    pid = data.get('project_id', '')
                    item = self.server.project_store.add_checklist_item(
                        pid,
                        data.get('title', ''),
                        category=data.get('category', 'general'),
                        due_date=data.get('due_date', ''),
                    )
                    return self.send_payload(200, {'item': item, **self.server.project_store.snapshot(active_project_id=pid)})
                if action == 'toggle':
                    item = self.server.project_store.toggle_checklist_item(data.get('item_id', ''), completed=data.get('completed'))
                    return self.send_payload(200, {'item': item, **self.server.project_store.snapshot(active_project_id=item['project_id'])})
                if action == 'delete':
                    deleted = self.server.project_store.delete_checklist_item(data.get('item_id', ''))
                    return self.send_payload(200, {'deleted': deleted, **self.server.project_store.snapshot()})
                raise ValueError('清单操作仅支持 add、toggle 或 delete。')
            if route == '/api/submission-readiness':
                from prototype.submission_readiness import evaluate_submission_readiness
                doc = data.get('document') or data.get('input')
                return self.send_payload(200, evaluate_submission_readiness(doc, data.get('review'), revision=data.get('revision')))
            if route == '/api/agent/plan':
                from prototype.task_planner import plan_research_task
                return self.send_payload(200, plan_research_task(
                    data.get('goal', ''),
                    data.get('document'),
                    allow_model=bool(data.get('allow_model', False)),
                ))
            if route == '/api/agent/plan-execute':
                from prototype.task_planner import execute_research_task
                return self.send_payload(200, execute_research_task(
                    self.server.task_store,
                    data.get('goal', ''),
                    data.get('document'),
                    allow_model=bool(data.get('allow_model', False)),
                    pause_after_step=data.get('pause_after_step'),
                    experience_store=self.server.experience_store,
                ))
            if route == '/api/agent/tasks/resume':
                from prototype.task_planner import resume_research_task
                return self.send_payload(200, resume_research_task(
                    self.server.task_store,
                    data.get('task_id', ''),
                    data.get('document'),
                    retry_failed=bool(data.get('retry_failed', True)),
                    pause_after_step=data.get('pause_after_step'),
                    experience_store=self.server.experience_store,
                ))
            if route == '/api/agent/tasks/cancel':
                from prototype.task_planner import cancel_research_task
                return self.send_payload(200, cancel_research_task(
                    self.server.task_store,
                    data.get('task_id', ''),
                ))
            if route == '/api/agent/command-route':
                from prototype.task_planner import route_natural_command
                return self.send_payload(200, route_natural_command(data.get('query', '')))
            if route == '/api/consistency-network':
                from prototype.consistency_network import analyze_consistency_network
                doc = data.get('document')
                if not isinstance(doc, dict):
                    raise ValueError('科研一致性网络请求必须提供 document 对象')
                rev = data.get('review') if isinstance(data.get('review'), dict) else None
                revision = data.get('revision') if isinstance(data.get('revision'), dict) else None
                return self.send_payload(200, analyze_consistency_network(doc, rev, revision=revision))
            if route == '/api/v6/evidence-intelligence':
                from prototype.evidence_engine import analyze_evidence_intelligence
                doc = data.get('document')
                if not isinstance(doc, dict):
                    raise ValueError('证据智能引擎请求必须提供 document 对象')
                return self.send_payload(200, analyze_evidence_intelligence(
                    doc,
                    data.get('review') if isinstance(data.get('review'), dict) else None,
                    revision=data.get('revision') if isinstance(data.get('revision'), dict) else None,
                    previous_document=data.get('previous_document') if isinstance(data.get('previous_document'), dict) else None,
                    previous_review=data.get('previous_review') if isinstance(data.get('previous_review'), dict) else None,
                    rebuttal=data.get('rebuttal'),
                ))
            if route == '/api/v6/evidence-invalidation':
                from prototype.evidence_engine import detect_evidence_invalidation, run_qasper_invalidation_demo
                if data.get('mode') == 'qasper_demo':
                    return self.send_payload(200, run_qasper_invalidation_demo())
                prev_doc = data.get('previous_document')
                curr_doc = data.get('current_document')
                if not isinstance(prev_doc, dict) or not isinstance(curr_doc, dict):
                    raise ValueError('跨版本证据失效检测需提供 previous_document 与 current_document，或指定 mode=qasper_demo')
                return self.send_payload(200, detect_evidence_invalidation(
                    prev_doc,
                    data.get('previous_review') if isinstance(data.get('previous_review'), dict) else None,
                    curr_doc,
                    current_review=data.get('current_review') if isinstance(data.get('current_review'), dict) else None,
                    rebuttal=data.get('rebuttal'),
                ))
            if route == '/api/v6/agent/runs':
                from prototype.agent_orchestrator_v6 import create_and_run_v6_task
                doc = data.get('document')
                if not isinstance(doc, dict):
                    raise ValueError('启动 V6 Agent 任务必须提供 document 对象')
                return self.send_payload(200, create_and_run_v6_task(
                    doc,
                    data.get('goal', ''),
                    project_id=str(data.get('project_id') or ''),
                    budget=data.get('budget') if isinstance(data.get('budget'), dict) else None,
                    allow_model=bool(data.get('allow_model', False)),
                    pause_after_step=data.get('pause_after_step'),
                    idempotency_key=data.get('idempotency_key'),
                    force_new=bool(data.get('force_new', False)),
                    db_path=self.server.task_store.path,
                    inject_failure_step=data.get('inject_failure_step'),
                    venue_target=str(data.get('venue_target') or ''),
                    baseline_document=data.get('baseline_document') if isinstance(data.get('baseline_document'), dict) else None,
                    previous_document=data.get('previous_document') if isinstance(data.get('previous_document'), dict) else None,
                    prior_anchors=data.get('prior_anchors') if isinstance(data.get('prior_anchors'), list) else None,
                    rebuttal_text=str(data.get('rebuttal_text') or ''),
                    reviewer_comments=data.get('reviewer_comments') if isinstance(data.get('reviewer_comments'), list) else None,
                    extra_tools=data.get('extra_tools') if isinstance(data.get('extra_tools'), list) else None,
                    experience_store=self.server.experience_store,
                ))
            if route == '/api/v6/agent/runs/resume':
                from prototype.agent_orchestrator_v6 import resume_v6_task
                return self.send_payload(200, resume_v6_task(
                    str(data.get('run_id') or ''),
                    data.get('document') if isinstance(data.get('document'), dict) else {},
                    decision=data.get('decision'),
                    checkpoint_id=data.get('checkpoint_id'),
                    author_note=str(data.get('author_note') or ''),
                    db_path=self.server.task_store.path,
                    budget=data.get('budget') if isinstance(data.get('budget'), dict) else None,
                    pause_after_step=data.get('pause_after_step'),
                    experience_store=self.server.experience_store,
                    inject_failure_step=data.get('inject_failure_step'),
                ))
            if route == '/api/v6/agent/runs/replan':
                from prototype.agent_orchestrator_v6 import replan_v6_task
                return self.send_payload(200, replan_v6_task(
                    str(data.get('run_id') or ''),
                    data.get('document') if isinstance(data.get('document'), dict) else {},
                    new_goal=str(data.get('new_goal') or ''),
                    extra_tools=data.get('extra_tools') if isinstance(data.get('extra_tools'), list) else None,
                    db_path=self.server.task_store.path,
                    allow_model=data.get('allow_model') if isinstance(data.get('allow_model'), bool) else None,
                    budget=data.get('budget') if isinstance(data.get('budget'), dict) else None,
                    experience_store=self.server.experience_store,
                ))
            if route == '/api/v6/agent/runs/cancel':
                from prototype.agent_orchestrator_v6 import cancel_v6_task
                return self.send_payload(200, cancel_v6_task(
                    str(data.get('run_id') or ''),
                    reason=str(data.get('reason') or ''),
                    db_path=self.server.task_store.path,
                ))
            if route == '/api/v6/benchmark/run':
                from prototype.v6_benchmark_suite import run_v6_benchmark
                return self.send_payload(200, run_v6_benchmark(
                    modes=data.get('modes') if isinstance(data.get('modes'), list) else None,
                    case_ids=data.get('case_ids') if isinstance(data.get('case_ids'), list) else None,
                    repeats=int(data.get('repeats', 1)),
                    store=self.server.v6_benchmark_store,
                    save=bool(data.get('save', True)),
                    label=data.get('label'),
                ))
            if route == '/api/v6/benchmark/compare':
                from prototype.v6_benchmark_suite import compare_benchmark_run_ids
                return self.send_payload(200, compare_benchmark_run_ids(
                    self.server.v6_benchmark_store,
                    str(data.get('run_id_a') or ''),
                    str(data.get('run_id_b') or ''),
                ))
            if route == '/api/v6/venue-templates':
                from prototype.venue_templates import create_custom_template
                tpl_kwargs = {k: v for k, v in data.items() if k != 'db_path'}
                created = create_custom_template(db_path=self.server.project_store.path, **tpl_kwargs)
                return self.send_payload(200, {'template': created})
            if route == '/api/v6/venue-gap-analysis':
                from prototype.venue_templates import evaluate_venue_gap_analysis
                doc = data.get('document') or data.get('input')
                if not isinstance(doc, dict):
                    raise ValueError('投稿差距分析必须提供 document 对象')
                return self.send_payload(200, evaluate_venue_gap_analysis(
                    doc,
                    data.get('review') if isinstance(data.get('review'), dict) else None,
                    template_id=str(data.get('template_id') or 'generic_preprint_v1'),
                    custom_template=data.get('custom_template') if isinstance(data.get('custom_template'), dict) else None,
                    project_id=str(data.get('project_id') or '') or None,
                    db_path=self.server.project_store.path,
                ))
            if route == '/api/v6/project-timeline':
                pid = str(data.get('project_id') or '')
                if not pid:
                    snap = self.server.project_store.snapshot()
                    pid = snap.get('active_project_id') or (snap.get('projects') or [{}])[0].get('id', '')
                ev = self.server.project_context_store.record_timeline_event(
                    pid,
                    str(data.get('event_type') or 'note'),
                    str(data.get('module') or 'workspace'),
                    str(data.get('actor') or 'author'),
                    str(data.get('title') or ''),
                    detail=data.get('detail') if isinstance(data.get('detail'), dict) else None,
                    session_id=str(data.get('session_id') or ''),
                    manuscript_title=str(data.get('manuscript_title') or ''),
                )
                return self.send_payload(200, {'event': ev})
            if route == '/api/v6/annotations':
                pid = str(data.get('project_id') or '')
                if not pid:
                    snap = self.server.project_store.snapshot()
                    pid = snap.get('active_project_id') or (snap.get('projects') or [{}])[0].get('id', '')
                ann = self.server.project_context_store.add_annotation(
                    pid,
                    str(data.get('paragraph_id') or ''),
                    str(data.get('note_text') or ''),
                    manuscript_key=str(data.get('manuscript_key') or ''),
                    quote_text=str(data.get('quote_text') or ''),
                    tag=str(data.get('tag') or 'general'),
                )
                return self.send_payload(200, {'annotation': ann})
            if route == '/api/v6/prompt-injection-scan':
                from prototype.security_audit import scan_prompt_injection
                target = data.get('document') if 'document' in data else (data.get('text') if 'text' in data else data)
                return self.send_payload(200, scan_prompt_injection(target))
            if route == '/api/v7/figures/analyze':
                from prototype.v7_api_bridge import handle_v7_figures_analyze
                return self.send_payload(200, handle_v7_figures_analyze(data))
            if route == '/api/v7/cross-paper/verify':
                from prototype.v7_api_bridge import handle_v7_cross_paper_verify
                return self.send_payload(200, handle_v7_cross_paper_verify(data))
            if route == '/api/v7/deep-quality':
                from prototype.v7_api_bridge import handle_v7_deep_quality
                return self.send_payload(200, handle_v7_deep_quality(data, project_db_path=self.server.project_store.path))
            if route == '/api/v7/project-space/assets':
                pid = str(data.get('project_id') or '')
                if not pid:
                    snap = self.server.project_store.snapshot()
                    pid = snap.get('active_project_id') or (snap.get('projects') or [{}])[0].get('id', '')
                asset = self.server.project_knowledge_store.register_asset(
                    pid,
                    str(data.get('asset_type') or 'manuscript'),
                    str(data.get('title') or ''),
                    version_label=str(data.get('version_label') or 'v1'),
                    source_uri=str(data.get('source_uri') or data.get('source_ref') or ''),
                    metadata=data.get('metadata') if isinstance(data.get('metadata'), dict) else None,
                    document=data.get('document') if isinstance(data.get('document'), dict) else (data.get('document_snapshot') if isinstance(data.get('document_snapshot'), dict) else None),
                    parent_asset_id=str(data.get('parent_asset_id') or ''),
                )
                return self.send_payload(200, {'asset': asset})
            if route == '/api/v7/project-space/cross-check':
                pid = str(data.get('project_id') or '')
                if not pid:
                    snap = self.server.project_store.snapshot()
                    pid = snap.get('active_project_id') or (snap.get('projects') or [{}])[0].get('id', '')
                manuscripts = data.get('manuscripts') if isinstance(data.get('manuscripts'), list) else None
                return self.send_payload(200, self.server.project_knowledge_store.analyze_cross_manuscript_consistency(pid, manuscripts=manuscripts))
            if route == '/api/v7/project-space/memory':
                pid = str(data.get('project_id') or '')
                if not pid:
                    snap = self.server.project_store.snapshot()
                    pid = snap.get('active_project_id') or (snap.get('projects') or [{}])[0].get('id', '')
                try:
                    entry = self.server.project_knowledge_store.add_memory(
                        pid,
                        str(data.get('memory_type') or 'hypothesis'),
                        str(data.get('content') or ''),
                        title=str(data.get('title') or ''),
                        source_locator=str(data.get('source_locator') or ''),
                        source_asset_id=str(data.get('source_asset_id') or ''),
                        actor=str(data.get('actor') or 'author'),
                        verification_status=(str(data.get('verification_status')) if data.get('verification_status') else None),
                        downgrade_on_gate=bool(data.get('downgrade_on_gate', False)),
                        metadata=data.get('metadata') if isinstance(data.get('metadata'), dict) else None,
                    )
                except PermissionError as exc:
                    return self.send_payload(403, {'error': str(exc), 'gate': 'author_only_confirmed_fact'})
                return self.send_payload(200, {'memory': entry})
            if route == '/api/v7/benchmark/run':
                from prototype.v7_api_bridge import handle_v7_benchmark_run
                return self.send_payload(200, handle_v7_benchmark_run(data, benchmark_store=self.server.v6_benchmark_store))
            if route == '/api/v8/open-research/fetch':
                from prototype.open_research_provenance import SecurityPolicyError
                from prototype.v8_api_bridge import handle_v8_open_research_fetch
                cache_db = self.server.project_store.path.parent / 'open_research_cache.sqlite3'
                try:
                    return self.send_payload(200, handle_v8_open_research_fetch(data, cache_db_path=cache_db))
                except SecurityPolicyError as exc:
                    return self.send_payload(403, {'error': str(exc), 'code': getattr(exc, 'code', 'security_policy_blocked')})
            if route == '/api/v8/figures/v2/analyze':
                from prototype.v8_api_bridge import handle_v8_figures_v2_analyze
                return self.send_payload(200, handle_v8_figures_v2_analyze(data))
            if route == '/api/v8/evidence-network/v2':
                from prototype.v8_api_bridge import handle_v8_evidence_network_v2
                return self.send_payload(200, handle_v8_evidence_network_v2(data))
            if route == '/api/v8/benchmarks/run':
                from prototype.v8_api_bridge import handle_v8_benchmarks_run
                return self.send_payload(200, handle_v8_benchmarks_run(data))
            if route == '/api/v8/benchmarks/v3':
                from prototype.v8_api_bridge import handle_v8_benchmarks_v3_run
                return self.send_payload(200, handle_v8_benchmarks_v3_run(data))
            if route == '/api/v8/benchmarks/v4':
                from prototype.v8_api_bridge import handle_v8_benchmarks_v4_run
                return self.send_payload(200, handle_v8_benchmarks_v4_run(data))
            if route == '/api/v8/model-resilience':
                from prototype.v8_api_bridge import handle_v8_model_resilience_run
                return self.send_payload(200, handle_v8_model_resilience_run(data))
            if route.startswith('/api/v8/quality/') or route.startswith('/api/v8/experts/') or route == '/api/v8/tickets' or route.startswith('/api/v8/workspace/') or route.startswith('/api/v8/trace/') or route == '/api/v8/tasks' or route.startswith('/api/v8/tasks/'):
                from prototype import v8_api_bridge as v8b
                sdir = self.server.project_store.path.parent
                try:
                    if route == '/api/v8/tasks':
                        return self.send_payload(200, v8b.handle_v8_tasks_post(data, storage_dir=sdir))
                    if route == '/api/v8/tasks/experience/rollback':
                        return self.send_payload(200, v8b.handle_v8_tasks_experience_rollback(data, storage_dir=sdir))
                    if route == '/api/v8/quality/analyze':
                        return self.send_payload(200, v8b.handle_v8_quality_analyze(data, storage_dir=sdir))
                    if route == '/api/v8/quality/report':
                        return self.send_payload(200, v8b.handle_v8_quality_report(data, storage_dir=sdir))
                    if route == '/api/v8/quality/rules':
                        return self.send_payload(200, v8b.handle_v8_quality_rules_post(data, storage_dir=sdir))
                    if route == '/api/v8/quality/rules/candidates':
                        return self.send_payload(200, v8b.handle_v8_quality_candidates_post(data, storage_dir=sdir))
                    if route == '/api/v8/quality/evidence':
                        return self.send_payload(200, v8b.handle_v8_quality_evidence(data, storage_dir=sdir))
                    if route == '/api/v8/quality/recheck':
                        return self.send_payload(200, v8b.handle_v8_quality_recheck(data, storage_dir=sdir))
                    if route == '/api/v8/experts/route':
                        return self.send_payload(200, v8b.handle_v8_experts_route(data))
                    if route == '/api/v8/experts/execute':
                        return self.send_payload(200, v8b.handle_v8_experts_execute(data, storage_dir=sdir))
                    if route == '/api/v8/experts/counter-review':
                        return self.send_payload(200, v8b.handle_v8_experts_counter_review(data))
                    if route == '/api/v8/experts/adjudicate':
                        return self.send_payload(200, v8b.handle_v8_experts_adjudicate(data))
                    if route == '/api/v8/tickets':
                        return self.send_payload(200, v8b.handle_v8_tickets_post(data, storage_dir=sdir))
                    if route == '/api/v8/workspace/memory':
                        return self.send_payload(200, v8b.handle_v8_workspace_memory_post(data, storage_dir=sdir))
                    if route == '/api/v8/workspace/impact':
                        return self.send_payload(200, v8b.handle_v8_workspace_impact(data))
                    if route == '/api/v8/workspace/readiness':
                        return self.send_payload(200, v8b.handle_v8_workspace_readiness(data, storage_dir=sdir))
                    if route == '/api/v8/workspace/explain':
                        return self.send_payload(200, v8b.handle_v8_workspace_explain(data))
                    if route == '/api/v8/workspace/pipeline':
                        return self.send_payload(200, v8b.handle_v8_workspace_pipeline(data, storage_dir=sdir))
                    if route == '/api/v8/trace/explorer':
                        return self.send_payload(200, v8b.handle_v8_trace_explorer(data, storage_dir=sdir))
                    if route == '/api/v8/trace/judgment-panel':
                        return self.send_payload(200, v8b.handle_v8_trace_judgment_panel(data))
                    if route == '/api/v8/trace/efficiency':
                        return self.send_payload(200, v8b.handle_v8_trace_efficiency(data, storage_dir=sdir))
                    if route == '/api/v8/trace/demo-12act':
                        return self.send_payload(200, v8b.handle_v8_trace_demo_12act(data, storage_dir=sdir))
                except PermissionError as exc:
                    return self.send_payload(403, {'error': str(exc), 'code': getattr(exc, 'code', 'epistemic_permission_denied')})
                except KeyError as exc:
                    return self.send_payload(404, {'error': str(exc), 'code': 'resource_not_found'})
                except ValueError as exc:
                    return self.send_payload(400, {'error': str(exc), 'code': getattr(exc, 'code', 'invalid_request')})
            if route == '/api/archive-search':
                from prototype.archive_search import search_archives
                if not self.server.archive_search_lock.acquire(blocking=False):
                    return self.send_payload(429, {'error': '另一项档案检索正在进行，请稍后重试。'})
                try:
                    result = search_archives(self.server.session_store, data)
                finally:
                    self.server.archive_search_lock.release()
                return self.send_payload(200, result)
            if route == '/api/workspace-assistant':
                from prototype.session_store import SessionStore
                from prototype.workspace_assistant import answer_workspace
                if set(data) != {'session', 'prompt'}:
                    raise ValueError('助手请求须提供session与prompt')
                session = SessionStore.validate_payload(data['session'])
                return self.send_payload(200, answer_workspace(data['prompt'], session))
            if route == '/api/evidence-chain':
                from prototype.evidence_chain import build_evidence_chain
                from prototype.session_store import SessionStore
                if set(data) != {'session'}:
                    raise ValueError('证据链请求须提供session')
                session = SessionStore.validate_payload(data['session'])
                return self.send_payload(200, build_evidence_chain(session))
            if route == '/api/report':
                from prototype.report_export import build_author_report
                if set(data)!={'session'}:raise ValueError('报告请求须提供session')
                return self.send_payload(200,build_author_report(data['session']))
            if route == '/api/insights':
                from prototype.insights import build_insights
                if set(data) - {'input','review','history','provenance','material_changed'} or 'input' not in data or 'review' not in data:
                    raise ValueError('质量指标请求需包含 input 与 review，且不能含其他字段')
                if not isinstance(data.get('material_changed', False), bool):
                    raise ValueError('material_changed 必须为布尔值')
                return self.send_payload(200, build_insights(data['input'], data['review'],
                                                             data.get('history'), data.get('provenance'),
                                                             material_changed=data.get('material_changed', False)))
            if route in ('/api/counterevidence-preview','/api/counterevidence'):
                from prototype.counterevidence import build_counterevidence_pack, review_counterevidence
                keys={'session','full_source'} | ({'consent'} if route=='/api/counterevidence' else set())
                if set(data)!=keys:raise ValueError('全文反证请求字段不完整或含未知字段')
                if route=='/api/counterevidence' and data['consent'] is not True:
                    raise ValueError('请先单独同意将候选意见及入选全文片段发送至模型服务')
                pack=build_counterevidence_pack(data['session'],data['full_source'])
                if route=='/api/counterevidence-preview':return self.send_payload(200,pack)
                from prototype.model_adapter import model_status
                if pack.get('candidates') and not model_status().get('configured'):
                    return self.send_payload(409,{'error':'尚未配置模型凭据，请运行本机配置脚本'})
                def run_counter(document_session,full_source):
                    if self.server.audit_mode=='openjiuwen-workflow':
                        from prototype.jiuwen_counterevidence import run_counterevidence
                        return asyncio.run(run_counterevidence(document_session,full_source))
                    return review_counterevidence(document_session,full_source)
                return self.send_payload(202,self.server.jobs.submit(run_counter,data['session'],data['full_source']))
            if route == '/api/revision':
                from prototype.revision import compute_revision
                if set(data) != {'baseline','current'}:
                    raise ValueError('请仅提供baseline和current会话对象')
                return self.send_payload(200,compute_revision(data['baseline'],data['current']))
            if route == '/api/import-audit':
                from prototype.audit_io import import_audit
                if set(data)!={'audit'}:raise ValueError('请提供audit对象')
                return self.send_payload(200,import_audit(data['audit']))
            if route == '/api/scope':
                from prototype.scope import select_document_pages
                return self.send_payload(200,select_document_pages(data['input'],data.get('provenance'),data.get('start_page'),data.get('end_page')))
            if route == '/api/import':
                from prototype.ingest import ingest_document
                encoded = data.get('content_base64')
                if not isinstance(encoded, str):
                    raise ValueError('文件内容必须为base64字符串')
                result = ingest_document(data.get('filename'), base64.b64decode(encoded, validate=True),
                                         reviewed_pdf=data.get('reviewed_pdf'))
                return self.send_payload(200, result)
            if route == '/api/experiment':
                from prototype.ingest import parse_experiment_csv
                return self.send_payload(200, parse_experiment_csv(data.get('content')))
            if route == '/api/references':
                from prototype.references import check_references
                doc = data['input']
                validate_input(doc)
                return self.send_payload(200, check_references(doc))
            if route == '/api/sessions':
                return self.send_payload(200, {'id': self.server.session_store.save(data)})
            if route == '/api/triage':
                from prototype.triage import append_decision
                doc=data['input']
                validate_input(doc)
                refs=data.get('reference_checks',[])
                if isinstance(refs,dict):refs=refs.get('checks')
                events=append_decision(doc,data.get('semantic'),refs,data.get('triage',[]),
                                       data.get('candidate_id'),data.get('action'),data.get('note'))
                return self.send_payload(200,{'triage':events,'event':events[-1]})
            if route == '/api/semantic':
                if data.get('consent') is not True:
                    raise ValueError('请先明确同意将当前稿件段落发送给所选模型服务')
                doc = data['input']
                validate_input(doc)
                from prototype.model_adapter import model_status
                if not model_status().get('configured'):
                    return self.send_payload(409, {'error': '尚未配置模型凭据，请运行本机配置脚本'})
                checks = data.get('reference_checks')
                if isinstance(checks, dict):
                    checks = checks.get('checks')
                if checks is not None and not isinstance(checks, list):
                    raise ValueError('引文核验结果应为checks数组')
                def run_model(document, reference_checks):
                    if self.server.audit_mode == 'openjiuwen-workflow':
                        from prototype.jiuwen_semantic import run_semantic
                        return asyncio.run(run_semantic(document, reference_checks))
                    from prototype.quality_review import review_with_quality
                    result = review_with_quality(document, reference_checks)
                    result['orchestration'] = {'engine': 'direct-model-call'}
                    return result
                return self.send_payload(202, self.server.jobs.submit(run_model, doc, checks))
            if route == '/api/recheck-changes':
                from prototype.closure_evidence import build_closure_evidence
                if set(data) != {'review', 'history'} or not isinstance(data['history'], list):
                    raise ValueError('请提供本次复核记录及其历史版本。')
                return self.send_payload(200, build_closure_evidence(data['review'], data['history']))
            if route == '/api/numeric-evidence':
                from prototype.numeric_evidence import numeric_evidence_for_review
                if set(data) - {'review', 'group', 'offset'}:
                    raise ValueError('数值底稿请求含有未识别的字段。')
                result = numeric_evidence_for_review(data['review'], data['group'], data.get('offset', 0))
                return self.send_payload(200, result)
            if route == '/api/claim-extraction':
                from prototype.claim_extraction import extract_claims, selected_paragraph
                from prototype.model_adapter import model_status
                if set(data) != {'input', 'paragraph_id', 'consent'} or data['consent'] is not True:
                    raise ValueError('请选择一个段落，单独同意把该段文字与段落 ID 发给模型。')
                doc, pid = data['input'], data['paragraph_id']
                selected_paragraph(doc, pid)
                if not model_status().get('configured'):
                    return self.send_payload(409, {'error': '尚未配置模型凭据，请运行本机配置脚本'})
                return self.send_payload(202, self.server.jobs.submit(extract_claims, doc, pid))
            if route == '/api/expert-panel':
                if data.get('consent') is not True:
                    raise ValueError('请先明确同意将当前稿件段落发送给所选模型服务，用于多角色专家评审')
                doc = data['input']
                validate_input(doc)
                from prototype.model_adapter import model_status
                if not model_status().get('configured'):
                    return self.send_payload(409, {'error': '尚未配置模型凭据，请运行本机配置脚本'})
                def run_panel(document):
                    if self.server.audit_mode == 'openjiuwen-workflow':
                        from prototype.jiuwen_expert_panel import run_expert_panel_workflow
                        return asyncio.run(run_expert_panel_workflow(document))
                    from prototype.expert_panel import run_expert_panel
                    result = run_expert_panel(document)
                    result['orchestration'] = {'engine': 'direct-model-call'}
                    return result
                return self.send_payload(202, self.server.jobs.submit(run_panel, doc))
            if route == '/api/rebuttal' and self.server.audit_mode == 'openjiuwen-workflow':
                from prototype.jiuwen_adapter import run_rebuttal
                result = asyncio.run(run_rebuttal(data['review'], data.get('input'), data.get('response', '')))
            elif route == '/api/rebuttal':
                result = rebuttal(data['review'], data.get('input'), data.get('response', ''))
            elif self.server.audit_mode == 'openjiuwen-workflow':
                from prototype.jiuwen_adapter import run_review
                result = asyncio.run(run_review(data))
            else:
                result = review(data)
            self.send_payload(200, result)
        except sqlite3.OperationalError as exc:
            print(f'[lunheng-503] POST {urlsplit(self.path).path} OperationalError: {exc}', file=sys.stderr, flush=True)
            self.send_payload(503, {'error': SESSION_STORAGE_UNAVAILABLE})
        except (ValueError, KeyError, TypeError, RecursionError) as exc:
            self.send_payload(400, {'error': str(exc)})
        except Exception:
            traceback.print_exc(file=sys.stderr)
            sys.stderr.flush()
            self.send_payload(500, {'error': '审计执行失败，请检查服务端运行环境；未返回成功报告'})


def create_server(port=8769, mode='offline-rules', *, db_path=None, host='127.0.0.1'):
    missing = missing_assets(WEB)
    if missing:
        raise ValueError('无法启动工作台，缺少或无法读取 ' + '、'.join(missing))
    server = ThreadingHTTPServer((host, port), Handler)
    server.audit_mode = mode
    server.model_settings_lock = Lock()
    server.archive_search_lock = Lock()
    server.session_store = SessionStore(db_path or Path(__file__).resolve().parents[1] / '.local' / 'sessions.sqlite3')
    server.jobs = JobManager(state_path=server.session_store.path.parent / 'jobs.json')
    from prototype.workflow_api import WorkflowService
    from prototype.audit_experience import AuditExperienceStore
    from prototype.jiuwen_swarm import AgenticSwarmRunner
    server.workflow_service=WorkflowService(server.session_store.path.parent/'workswarm')
    server.agentic_swarm_runner = AgenticSwarmRunner(storage_root=server.session_store.path.parent / 'workswarm_agentic')
    server.experience_store = AuditExperienceStore(server.session_store.path.parent / 'experience.sqlite3')
    from prototype.projects_store import ProjectWorkspaceStore
    from prototype.project_timeline import ProjectContextStore
    from prototype.project_knowledge_space import ProjectKnowledgeSpaceStore
    from prototype.task_planner import ResearchTaskStore
    from prototype.v6_benchmark_suite import BenchmarkHistoryStore
    server.project_store = ProjectWorkspaceStore(server.session_store.path.parent / 'projects.sqlite3')
    server.project_context_store = ProjectContextStore(server.session_store.path.parent / 'projects.sqlite3')
    server.project_knowledge_store = ProjectKnowledgeSpaceStore(server.session_store.path.parent / 'projects.sqlite3')
    server.task_store = ResearchTaskStore(server.session_store.path.parent / 'agent_tasks.sqlite3')
    server.v6_benchmark_store = BenchmarkHistoryStore(server.session_store.path.parent / 'v6_benchmarks.sqlite3')
    server.local_model_config_path = server.session_store.path.parent / 'model_config.json'
    # 在对外提供 HTTP 服务前同步完成 V8 库建表/WAL/内置规则播种，避免首波并发请求触发并发 DDL
    from prototype.quality_rules import QualityRuleStore
    from prototype.ticket_workflow_v2 import TicketWorkflowStoreV2
    from prototype.research_innovations_v2 import ResearchDecisionMemoryStore
    v8_sdir = server.session_store.path.parent
    QualityRuleStore(v8_sdir / 'v8_quality_rules.sqlite3')
    TicketWorkflowStoreV2(v8_sdir / 'v8_workspace_v2.sqlite3')
    ResearchDecisionMemoryStore(v8_sdir / 'v8_workspace_v2.sqlite3')
    if mode == 'openjiuwen-workflow':
        start_background_prewarm()
    return server


def build_arg_parser():
    parser = argparse.ArgumentParser()
    parser.add_argument('--host', default='127.0.0.1', help='Bind address (default 127.0.0.1; use 0.0.0.0 inside containers)')
    parser.add_argument('--port', type=int, default=8770)
    parser.add_argument('--engine', choices=('offline-rules', 'openjiuwen-workflow'), default='openjiuwen-workflow')
    parser.add_argument('--db-path', help='Optional local session database path')
    return parser


_PREWARM_STATE: dict[str, object] = {'started': False, 'ready': False, 'error': None, 'thread': None}
_PREWARM_LOCK = Lock()


def start_background_prewarm():
    """Warm openJiuwen Workflow imports and real graph invocations off the request path (once per process)."""
    from threading import Thread

    def _warm():
        try:
            import time as _time
            _time.sleep(0.5)
            from prototype.privacy_logging import configure_private_sdk_logging
            configure_private_sdk_logging()
            from openjiuwen.core.workflow import Workflow  # noqa: F401
            from prototype.jiuwen_swarm import runtime_status
            runtime_status()
            from prototype.openjiuwen_stage_workflow import run_stage_workflow
            run_stage_workflow('lunheng_prewarm_probe', [('warmup', lambda: {'ready': True})])
            from prototype.jiuwen_adapter import run_review
            asyncio.run(run_review(sample_input()))
        except Exception as exc:
            _PREWARM_STATE['error'] = f'{type(exc).__name__}: {exc}'
            traceback.print_exc(file=sys.stderr)
            sys.stderr.flush()
        finally:
            _PREWARM_STATE['ready'] = True

    with _PREWARM_LOCK:
        existing = _PREWARM_STATE.get('thread')
        if _PREWARM_STATE['started'] and existing is not None:
            return existing
        t = Thread(target=_warm, name='lunheng-sdk-prewarm', daemon=True)
        _PREWARM_STATE['started'] = True
        _PREWARM_STATE['thread'] = t
        t.start()
        return t


def main():
    import importlib.util
    parser = build_arg_parser()
    args = parser.parse_args()
    if args.engine == 'openjiuwen-workflow' and importlib.util.find_spec('openjiuwen') is None:
        print('openJiuwen SDK 未安装，自动回退 offline-rules。', file=sys.stderr, flush=True)
        args.engine = 'offline-rules'
    try:
        server = create_server(args.port, args.engine, db_path=args.db_path, host=args.host)
    except ValueError as exc:
        parser.error(str(exc))
    start_background_prewarm()
    print(f'LunHeng listening on http://{args.host}:{server.server_port} ({args.engine})', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == '__main__':
    main()
