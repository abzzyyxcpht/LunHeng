"""Local-only HTTP entry point. No arbitrary file upload or URL fetching."""
from __future__ import annotations

import argparse
import asyncio
import base64
import json
import mimetypes
import sqlite3
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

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
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):
            pass  # Browser navigated away while a read-only request completed.

    def do_GET(self):
        if not self.request_is_local():
            return
        try:
            return self.handle_get()
        except sqlite3.OperationalError:
            return self.send_payload(503, {'error': SESSION_STORAGE_UNAVAILABLE})
        except (ValueError, TypeError, KeyError):
            return self.send_payload(400, {'error': '查询参数不正确'})
        except RuntimeError:
            return self.send_payload(503, {'error': '本机模型公开配置无法读取，请检查config/model.json'})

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
                      'llm_called': False, 'semantic_review': 'computed-facts-and-two-model-stages'}
            if missing:
                health.update(error='工作台资源不完整，无法正常打开。', missing=missing)
            return self.send_payload(503 if missing else 200, health)
        if route == '/api/model-status':
            from prototype.model_adapter import model_status
            return self.send_payload(200, model_status())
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
        if route not in ('/api/review', '/api/rebuttal', '/api/import', '/api/experiment', '/api/references', '/api/semantic', '/api/claim-extraction', '/api/numeric-evidence', '/api/recheck-changes', '/api/sessions', '/api/triage','/api/scope','/api/import-audit','/api/revision','/api/counterevidence-preview','/api/counterevidence','/api/expert-panel','/api/workflow/start','/api/workflow/respond','/api/report','/api/insights','/api/evidence-chain','/api/workspace-assistant'):
            self._discard_body()
            return self.send_payload(404, {'error': '接口不存在'})
        try:
            length = int(self.headers.get('Content-Length', '0'))
            limit = MAX_IMPORT_BODY if route in ('/api/import','/api/scope') else (MAX_SESSION_BODY if route in ('/api/sessions','/api/import-audit') else MAX_BODY)
            if route in ('/api/revision','/api/recheck-changes','/api/counterevidence-preview','/api/counterevidence'):
                limit = 9 * 1024 * 1024  # Two independently validated snapshots, each at most 4 MiB.
            if route in ('/api/workflow/start','/api/workflow/respond','/api/report','/api/numeric-evidence','/api/insights','/api/evidence-chain','/api/workspace-assistant'):
                limit = MAX_SESSION_BODY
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
        except sqlite3.OperationalError:
            self.send_payload(503, {'error': SESSION_STORAGE_UNAVAILABLE})
        except (ValueError, KeyError, TypeError, RecursionError) as exc:
            self.send_payload(400, {'error': str(exc)})
        except Exception:
            self.send_payload(500, {'error': '审计执行失败，请检查服务端运行环境；未返回成功报告'})


def create_server(port=8769, mode='offline-rules', *, db_path=None):
    missing = missing_assets(WEB)
    if missing:
        raise ValueError('无法启动工作台，缺少或无法读取 ' + '、'.join(missing))
    server = ThreadingHTTPServer(('127.0.0.1', port), Handler)
    server.audit_mode = mode
    server.session_store = SessionStore(db_path or Path(__file__).resolve().parents[1] / '.local' / 'sessions.sqlite3')
    server.jobs = JobManager(state_path=server.session_store.path.parent / 'jobs.json')
    from prototype.workflow_api import WorkflowService
    server.workflow_service=WorkflowService(server.session_store.path.parent/'workswarm')
    return server


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=8770)
    parser.add_argument('--engine', choices=('offline-rules', 'openjiuwen-workflow'), default='offline-rules')
    parser.add_argument('--db-path', help='Optional local session database path')
    args = parser.parse_args()
    try:
        server = create_server(args.port, args.engine, db_path=args.db_path)
    except ValueError as exc:
        parser.error(str(exc))
    print(f'LunHeng listening on http://127.0.0.1:{server.server_port} ({args.engine})', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == '__main__':
    main()
