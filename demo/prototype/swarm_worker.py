# Copyright (c) 2026 LunHeng. Apache-2.0.
"""JSON IPC worker for the installed WorkSwarm runtime; network is disabled.

Run only with the isolated WorkSwarm interpreter. The standard web process
must not import the newer SDK. stdout is exclusively one JSON response.
Use -m prototype.swarm_worker from demo, or this file's absolute path from
any directory. Pass --storage-root and one JSON request on stdin; use
tools/check_environment.py --require-workswarm in the app venv for diagnostics.
"""
from __future__ import annotations

import argparse
import asyncio
import copy
import hashlib
import importlib.metadata
import io
import json
import os
import re
import socket
import sys
import uuid
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from prototype import engine
from prototype.provenance import validate_provenance

RUN_ID = re.compile(r'^lh_[a-f0-9]{32}$')
FLOW = Path(__file__).parent / 'swarmflow' / 'lunheng_review_flow.py'
SCHEMA = 'lunheng.workswarm.run.v1'
MAX_STATE_BYTES = 24 * 1024 * 1024
_ORIGINAL_CONNECT = socket.socket.connect


def _disable_network(*args, **kwargs):
    raise RuntimeError('Network access is disabled in the deterministic WorkSwarm worker.')


def _local_connect(sock, address):
    # Windows asyncio builds its self-pipe with socket.socketpair(), whose
    # stdlib fallback connects to its own loopback listener. Preserve that IPC.
    if isinstance(address, tuple) and address[0] in ('127.0.0.1', '::1'):
        return _ORIGINAL_CONNECT(sock, address)
    return _disable_network()


def _sdk():
    from openjiuwen.agent_teams.workflow.engine.runner import run_workflow
    from openjiuwen.agent_teams.workflow.engine.backends.base import AgentBackend, AgentResult
    from openjiuwen.agent_teams.workflow.engine.errors import WorkflowAborted
    from openjiuwen.agent_teams.workflow.engine.progress import WorkflowProgressEvent
    return run_workflow, AgentBackend, AgentResult, WorkflowAborted, WorkflowProgressEvent


def runtime_info():
    _sdk()  # Distribution metadata alone is not evidence of importability.
    # The portable build ships the upstream standalone engine, without the
    # separate WorkSwarm server distribution or its chat/channel integrations.
    marker = Path(sys.executable).resolve().parent / 'portable-runtime.json'
    portable = json.loads(marker.read_text(encoding='utf-8')) if marker.is_file() else None
    return {
        'available': True,
        'workswarm_version': None if portable else importlib.metadata.version('workswarm'),
        'openjiuwen_version': portable['swarmflow_engine']['version'] if portable else importlib.metadata.version('openjiuwen'),
        'python_version': '.'.join(str(v) for v in sys.version_info[:3]),
        'implementation': 'openjiuwen.agent_teams.workflow.engine',
        'integration': 'portable-native-swarmflow' if portable else 'isolated-native-runtime',
        'service_deployed': False,
        'model_calls': 0,
        'network_access': 'external-disabled; loopback-only for asyncio IPC',
        'capabilities': ['map_parallel', 'phase', 'human', 'journal', 'wal_resume'],
        'boundary': '五项确定性规则工具与人工回应；未部署 WorkSwarm Web 服务，未运行模型角色辩论。',
    }


def _digest_file(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Store:
    def __init__(self, root):
        self.root = Path(root).resolve()

    def run_dir(self, run_id):
        if not isinstance(run_id, str) or not RUN_ID.fullmatch(run_id):
            raise ValueError('工作流运行编号无效。')
        candidate = self.root / run_id
        if candidate.is_symlink() or (candidate.exists() and candidate.resolve().parent != self.root):
            raise ValueError('工作流存储位置无效。')
        return candidate

    def load(self, run_id):
        path = self.run_dir(run_id) / 'state.json'
        if not path.is_file() or path.is_symlink() or path.stat().st_size > MAX_STATE_BYTES:
            raise ValueError('工作流运行记录不存在或过大。')
        try:
            state = json.loads(path.read_text(encoding='utf-8'))
            if not isinstance(state, dict):
                raise ValueError('工作流运行记录完整性校验失败。')
            checksum = state.pop('state_hash')
            if (checksum != engine.digest(state) or state['run_id'] != run_id
                    or state['schema_version'] != SCHEMA
                    or engine.digest(state['document']) != state['document_hash']):
                raise ValueError('工作流运行记录完整性校验失败。')
            for filename, expected in state.get('journal_hashes', {}).items():
                if filename not in ('journal.json', 'journal.json.wal'):
                    raise ValueError('工作流日志完整性校验失败。')
                log_path = path.parent / filename
                if not log_path.is_file() or log_path.is_symlink() or _digest_file(log_path) != expected:
                    raise ValueError('工作流日志完整性校验失败。')
            engine.validate_input(state['document'])
            validate_provenance(state['document'], state.get('source_provenance'))
            for review in state.get('history', []):
                if not engine.verify_review(review):
                    raise ValueError('工作流历史审计包完整性校验失败。')
            if state.get('review') and not engine.verify_review(state['review']):
                raise ValueError('工作流审计包完整性校验失败。')
            return state
        except (KeyError, TypeError, RecursionError, json.JSONDecodeError) as exc:
            raise ValueError('工作流运行记录完整性校验失败。') from exc

    def save(self, state):
        folder = self.run_dir(state['run_id'])
        folder.mkdir(parents=True, exist_ok=True)
        state['updated_at'] = datetime.now(timezone.utc).isoformat()
        state['journal_hashes'] = {name: _digest_file(folder / name)
                                  for name in ('journal.json', 'journal.json.wal')
                                  if (folder / name).is_file()}
        data = {**state, 'state_hash': engine.digest(state)}
        temporary = folder / 'state.json.tmp'
        temporary.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False), encoding='utf-8')
        os.replace(temporary, folder / 'state.json')


def public_result(state):
    return {key: copy.deepcopy(state.get(key)) for key in (
        'schema_version', 'run_id', 'status', 'review', 'history', 'provenance',
        'pending', 'events', 'runtime', 'created_at', 'updated_at', 'error',
    )}


async def execute_run(state, store, answer=None):
    run_workflow, AgentBackend, AgentResult, WorkflowAborted, ProgressEvent = _sdk()
    previous_events = list(state.get('events', []))
    pending = None

    def receive(event, source='openjiuwen-engine'):
        obj = {key: value for key, value in asdict(event).items() if value is not None}
        obj.update({'run_id': state['run_id'], 'workflow_name': 'lunheng_review', 'source': source})
        previous_events.append(obj)

    class HumanOnlyBackend(AgentBackend):
        """Real AgentBackend extension supporting human sessions only."""
        def __init__(self):
            super().__init__()
            self.sessions = set()

        async def run(self, prompt, opts, schema_json, *, call_key=None):
            raise RuntimeError('This workflow does not support model agent calls.')

        async def open_session(self, *, kind, instructions, opts, fork_data=None, member_name=None):
            if kind != 'human':
                raise RuntimeError('Only human sessions are enabled.')
            sid = str(len(self.sessions))
            self.sessions.add(sid)
            return sid

        async def send_turn(self, session_id, prompt, opts, schema_json, *, history=(), correlation_id=None):
            nonlocal pending
            if session_id not in self.sessions or not correlation_id:
                raise ValueError('无效的作者会话。')
            payload = json.loads(prompt)
            review = payload['review']
            if not engine.verify_review(review):
                raise ValueError('工作流审计包完整性校验失败。')
            state['initial_review'] = copy.deepcopy(review)
            state['review'] = copy.deepcopy(review)
            state['history'] = [copy.deepcopy(review)]
            pending = {'correlation_id': correlation_id, 'question': payload['question'],
                       'questions': payload['questions']}
            if answer is None:
                receive(ProgressEvent(kind='human_prompt', label=opts.get('label'),
                                      correlation_id=correlation_id, prompt=payload['question']),
                        'lunheng-human-backend')
                raise WorkflowAborted(reason='pause')
            if answer['correlation_id'] != correlation_id:
                raise ValueError('作者回应轮次与恢复运行不一致。')
            result = json.dumps({'response': answer['response'], 'input': answer['document']}, ensure_ascii=False)
            receive(ProgressEvent(kind='human_replied', label=opts.get('label'),
                                  correlation_id=correlation_id, answer=answer['response']),
                    'lunheng-human-backend')
            return AgentResult(text=result, tokens=0)

        async def close_session(self, session_id):
            self.sessions.discard(session_id)

        async def aclose(self):
            self.sessions.clear()

    folder = store.run_dir(state['run_id'])
    journal = folder / 'journal.json'
    args = {'document': state['document'], 'initial_review': state.get('initial_review')}
    try:
        output = await run_workflow(
            str(FLOW), args=args, backend=HumanOnlyBackend(), strict=True,
            journal_path=str(journal), resume=str(journal) if journal.exists() else None,
            wal_path=str(folder / 'journal.json.wal'), run_id=state['run_id'],
            progress_sink=receive,
        )
        if not engine.verify_review(output['review']):
            raise ValueError('工作流输出完整性校验失败。')
        state.update(output)
        state['status'] = 'completed'
        state['pending'] = None
        if answer is not None:
            state['provenance'] = answer['provenance']
    except WorkflowAborted as exc:
        if exc.reason != 'pause' or pending is None:
            raise RuntimeError('工作流异常中断。') from exc
        state['status'] = 'awaiting_author'
        state['pending'] = pending
        # The SDK writes the native pause WAL record and raises this control
        # signal; the host derives a UI lifecycle event, labelled as host-owned.
        receive(ProgressEvent(kind='workflow_paused', message='等待作者补证。'), 'lunheng-host')
    except Exception as exc:
        state['status'] = 'failed'
        state['error'] = '工作流执行失败：' + type(exc).__name__
        state['pending'] = None
        raise
    finally:
        state['events'] = previous_events
        store.save(state)
    return public_result(state)


def handle(request, root):
    if not isinstance(request, dict):
        raise ValueError('工作流请求必须是对象。')
    operation = request.get('operation')
    if operation == 'status':
        return runtime_info()
    store = Store(root)
    if operation == 'list':
        items = []
        if store.root.is_dir():
            for directory in store.root.iterdir():
                if not RUN_ID.fullmatch(directory.name):
                    continue
                try:
                    state = store.load(directory.name)
                    items.append({'run_id': state['run_id'], 'status': state['status'],
                                  'created_at': state['created_at'], 'updated_at': state['updated_at'],
                                  'title': state['document']['manuscript'].get('title', '未命名稿件')})
                except (ValueError, OSError):
                    continue
        return sorted(items, key=lambda item: item['updated_at'], reverse=True)[:100]
    if operation == 'get':
        return public_result(store.load(request.get('run_id')))
    if operation == 'start':
        document = request.get('document')
        engine.validate_input(document)
        validate_provenance(document, request.get('provenance'))
        now = datetime.now(timezone.utc).isoformat()
        state = {
            'schema_version': SCHEMA, 'run_id': 'lh_' + uuid.uuid4().hex,
            'status': 'running', 'document': copy.deepcopy(document),
            'document_hash': engine.digest(document), 'script_hash': _digest_file(FLOW),
            'source_provenance': request.get('provenance'), 'provenance': request.get('provenance'),
            'created_at': now, 'updated_at': now, 'events': [], 'history': [],
            'runtime': runtime_info(), 'review': None, 'pending': None,
        }
        store.save(state)
        return asyncio.run(execute_run(state, store))
    if operation != 'resume':
        raise ValueError('不支持的工作流操作。')
    folder = store.run_dir(request.get('run_id'))
    if not folder.is_dir():
        raise ValueError('工作流运行记录不存在。')
    # Native locking guards competing response requests from separate workers.
    from filelock import FileLock, Timeout
    try:
        with FileLock(str(folder / 'reply.lock'), timeout=1):
            state = store.load(request['run_id'])
            if state['status'] != 'awaiting_author':
                raise ValueError('此工作流当前未等待作者回应。')
            if request.get('correlation_id') != state['pending']['correlation_id']:
                raise ValueError('作者回应轮次不匹配。')
            if _digest_file(FLOW) != state['script_hash']:
                raise ValueError('工作流脚本已变化，请开启新运行；旧记录保留。')
            response = request.get('response')
            if not isinstance(response, str) or not response.strip() or len(response) > 20000:
                raise ValueError('作者说明必须为 1—20000 字符。')
            document = request.get('document')
            if document is None:
                document = state['document']
                provenance = state['source_provenance']
            else:
                provenance = request.get('provenance')
            engine.validate_input(document)
            validate_provenance(document, provenance)
            answer = {'correlation_id': request['correlation_id'], 'response': response,
                      'document': document, 'provenance': provenance}
            return asyncio.run(execute_run(state, store, answer))
    except Timeout as exc:
        raise ValueError('本轮作者回应正在处理，请稍后查看运行结果。') from exc


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--storage-root', required=True)
    args = parser.parse_args()
    socket.socket.connect = _local_connect
    socket.socket.connect_ex = _disable_network
    socket.create_connection = _disable_network
    capture = io.StringIO()
    try:
        raw = sys.stdin.read(MAX_STATE_BYTES + 1)
        if len(raw) > MAX_STATE_BYTES:
            raise ValueError('工作流请求过大。')
        request = json.loads(raw)
        with redirect_stdout(capture), redirect_stderr(capture):
            result = handle(request, args.storage_root)
        packet = {'ok': True, 'result': result}
    except ValueError as exc:
        packet = {'ok': False, 'error': {'type': 'ValueError', 'message': str(exc)}}
    except Exception as exc:
        packet = {'ok': False, 'error': {'type': type(exc).__name__, 'message': 'WorkSwarm 独立运行失败；请检查版本与环境。'}}
    sys.stdout.write(json.dumps(packet, ensure_ascii=False, allow_nan=False))


if __name__ == '__main__':
    main()
