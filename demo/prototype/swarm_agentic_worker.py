# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Isolated JSON IPC worker for the dual-track WorkSwarm Agentic SwarmFlow.

Runs strictly inside the isolated WorkSwarm interpreter (.workswarm-venv).
Unlike prototype/swarm_worker.py (which stays 100% network-disabled for rule-only
runs), this worker implements OpenJiuwenSwarmBackend(AgentBackend) supporting
both deterministic offline fixture mode (mock_mode=True) and user-consented
multi-protocol HTTPS LLM calls with native BudgetLedger token accounting.
"""
from __future__ import annotations

import argparse
import asyncio
import copy
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import re
import sys
import uuid

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from prototype import engine
from prototype.provenance import validate_provenance

RUN_ID = re.compile(r'^lhs_[a-f0-9]{32}$')
FLOW = Path(__file__).parent / 'swarmflow' / 'lunheng_agentic_swarm_flow.py'
SCHEMA = 'lunheng.workswarm.agentic.v1'
MAX_STATE_BYTES = 24 * 1024 * 1024


def _sdk():
    from openjiuwen.agent_teams.workflow.engine.runner import run_workflow
    from openjiuwen.agent_teams.workflow.engine.backends.base import AgentBackend, AgentResult
    from openjiuwen.agent_teams.workflow.engine.budget import BudgetLedger
    from openjiuwen.agent_teams.workflow.engine.errors import WorkflowAborted
    from openjiuwen.agent_teams.workflow.engine.progress import WorkflowProgressEvent
    return run_workflow, AgentBackend, AgentResult, BudgetLedger, WorkflowAborted, WorkflowProgressEvent


def _digest_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def runtime_info():
    _sdk()
    from prototype.swarm_worker import runtime_info as swarm_runtime_info
    runtime = swarm_runtime_info()
    identity = ('available', 'workswarm_version', 'openjiuwen_version',
                'python_version', 'implementation', 'integration')
    return {
        **{field: runtime[field] for field in identity},
        'capabilities': ['map_parallel', 'parallel', 'agent', 'verify', 'human', 'budget', 'journal', 'wal_resume'],
        'boundary': '双轨协同蜂群（确定性基线 + 4 角色盲审 + 逐字闸门 + 一票否决交叉质询 + WAL 人工恢复）；模型意见不自动关闭规则工单。',
    }


def _extract_json_obj(text: str) -> dict | None:
    if not isinstance(text, str) or not text.strip():
        return None
    cleaned = text.strip()
    fence = re.search(r'```(?:json)?\s*\n?(\{.*?\})\s*\n?```', cleaned, flags=re.DOTALL | re.IGNORECASE)
    if fence:
        cleaned = fence.group(1).strip()
    elif '{' in cleaned and '}' in cleaned:
        s, e = cleaned.find('{'), cleaned.rfind('}')
        if e > s:
            cleaned = cleaned[s:e + 1]
    try:
        obj = json.loads(cleaned)
        return obj if isinstance(obj, dict) else None
    except ValueError:
        return None


async def _call_remote_json(prompt: str, schema_json: dict | None, model_cfg: dict, api_key: str) -> tuple[dict | None, str, int]:
    """Single-turn zero-retry HTTPS call (OpenAI-compatible or Anthropic) for SwarmFlow agent()."""
    import httpx

    protocol = str(model_cfg.get('protocol') or 'openai').lower()
    base_url = str(model_cfg.get('base_url') or '').rstrip('/')
    model = str(model_cfg.get('model') or '')
    timeout = min(float(model_cfg.get('timeout_seconds', 60)), 90.0)
    system = (
        '你是论衡双轨协同蜂群中的专业审稿角色。严格输出唯一合法 JSON 对象，'
        '不要输出 Markdown 以外的解释文字；任何逐字 quote 必须原样复制自稿件。'
    )
    if schema_json:
        system += '\n输出必须严格符合以下 JSON Schema：\n' + json.dumps(schema_json, ensure_ascii=False, separators=(',', ':'))

    async with httpx.AsyncClient(timeout=timeout, follow_redirects=False, trust_env=False) as client:
        if protocol == 'anthropic':
            endpoint = f'{base_url}/v1/messages' if not base_url.endswith('/messages') else base_url
            resp = await client.post(
                endpoint,
                headers={
                    'x-api-key': api_key,
                    'anthropic-version': '2023-06-01',
                    'content-type': 'application/json',
                },
                json={
                    'model': model,
                    'max_tokens': 2048,
                    'system': system,
                    'messages': [{'role': 'user', 'content': prompt}],
                },
            )
            resp.raise_for_status()
            data = resp.json()
            text = '\n'.join(b.get('text', '') for b in data.get('content', []) if b.get('type') == 'text')
            usage = data.get('usage') or {}
            tokens = int(usage.get('input_tokens', 0) or 0) + int(usage.get('output_tokens', 0) or 0)
        else:
            from urllib.parse import urlsplit
            parsed = urlsplit(base_url)
            host = (parsed.hostname or '').lower()
            headers = {
                'Authorization': f'Bearer {api_key}',
                'Content-Type': 'application/json',
            }
            eff_base = base_url
            if host == 'opencode.ai' or host.endswith('.opencode.ai'):
                if parsed.path.rstrip('/') == '/zen/go':
                    eff_base = f'{base_url}/v1'
                headers['x-opencode-session'] = f'lunheng-swarm-{uuid.uuid4().hex[:12]}'
            endpoint = eff_base if eff_base.endswith('/chat/completions') else f'{eff_base}/chat/completions'
            resp = await client.post(
                endpoint,
                headers=headers,
                json={
                    'model': model,
                    'temperature': 0.2,
                    'max_tokens': 4096,
                    'messages': [
                        {'role': 'system', 'content': system},
                        {'role': 'user', 'content': prompt},
                    ],
                },
            )
            resp.raise_for_status()
            data = resp.json()
            choices = data.get('choices') or []
            text = str(((choices[0].get('message') or {}).get('content')) or '') if choices else ''
            usage = data.get('usage') or {}
            tokens = int(usage.get('total_tokens') or (int(usage.get('prompt_tokens', 0) or 0) + int(usage.get('completion_tokens', 0) or 0)))

    text = text.replace(api_key, '[REDACTED]')
    parsed = _extract_json_obj(text)
    return parsed, text, max(0, tokens)


def _mock_agent_response(prompt: str, opts: dict):
    """Deterministic fixture response for offline CI verification (tests verbatim gate + one-vote veto)."""
    payload = json.loads(prompt)
    stage = payload.get('stage')
    if stage == 'blind_review':
        doc = payload.get('document') or {}
        paras = (doc.get('manuscript') or {}).get('paragraphs') or []
        p0 = paras[0] if paras else {'id': 'P1', 'text': 'synthetic fallback paragraph text'}
        p_last = paras[-1] if len(paras) > 1 else p0
        role_id = payload.get('role_id')
        if role_id == 'methodology':
            structured = {
                'findings': [
                    {
                        'title': '实验划分与独立测试集声明待补强',
                        'severity': 'high',
                        'paragraph_id': p0['id'],
                        'quote': p0['text'][:min(36, len(p0['text']))],
                        'reason': '首段表述了评估结论，但未同步交代重复样本清洗策略与数据隔离步骤。',
                        'suggested_action': '在方法节补充训练/测试去重流程说明。',
                        'fact_ids': [],
                    },
                    {
                        'title': '故意注入的未绑定幻觉引文（测试逐字闸门拦截）',
                        'severity': 'medium',
                        'paragraph_id': p0['id'],
                        'quote': '这段捏造的引文在原文中完全不存在_UNBOUND',
                        'reason': '用于验证逐字证据闸门会自动拦截幻觉引文。',
                        'suggested_action': '应被闸门拦截。',
                        'fact_ids': [],
                    },
                ],
                'limitations': ['离线夹具模拟盲审输出，用于验证 SwarmFlow 引擎机制。'],
            }
        elif role_id == 'domain_scope':
            structured = {
                'findings': [
                    {
                        'title': '结论外推范围与单站点样本覆盖需进一步限定',
                        'severity': 'medium',
                        'paragraph_id': p_last['id'],
                        'quote': p_last['text'][:min(36, len(p_last['text']))],
                        'reason': '结论表述偏强，需结合实际采集站点数量明确适用边界。',
                        'suggested_action': '在讨论或局限性部分限定适用人群与场景。',
                        'fact_ids': [],
                    }
                ],
                'limitations': ['离线夹具模拟盲审输出。'],
            }
        else:
            structured = {'findings': [], 'limitations': ['本角色未发现额外越界项。']}
        return structured, 180

    if stage == 'cross_examination_verify':
        reviewer = payload.get('reviewer_role_id')
        prop = payload.get('proposal') or {}
        if '外推' in prop.get('title', '') and reviewer in ('methodology', 'statistics'):
            return {
                'decision': 'fail',
                'feedback': f'{payload.get("reviewer_role_name")} 提出反证意见：当前稿件在上下文中已交代数据规模背景，不应过度放大为方法学缺陷，建议保留分歧由作者自行定夺。',
            }, 95
        return {
            'decision': 'pass',
            'feedback': f'{payload.get("reviewer_role_name")} 复核逐字引文成立，认同该项待核查提示。',
        }, 90

    return {'findings': [], 'limitations': []}, 0


class Store:
    def __init__(self, root: Path | str):
        self.root = Path(root).resolve()

    def run_dir(self, run_id: str) -> Path:
        if not isinstance(run_id, str) or not RUN_ID.fullmatch(run_id):
            raise ValueError('双轨蜂群运行编号无效。')
        candidate = self.root / run_id
        if candidate.is_symlink() or (candidate.exists() and candidate.resolve().parent != self.root):
            raise ValueError('双轨蜂群存储位置无效。')
        return candidate

    def load(self, run_id: str) -> dict:
        path = self.run_dir(run_id) / 'state.json'
        if not path.is_file() or path.is_symlink() or path.stat().st_size > MAX_STATE_BYTES:
            raise ValueError('双轨蜂群运行记录不存在或过大。')
        state = json.loads(path.read_text(encoding='utf-8'))
        checksum = state.pop('state_hash', None)
        if checksum != engine.digest(state) or state.get('run_id') != run_id or state.get('schema_version') != SCHEMA:
            raise ValueError('双轨蜂群运行记录完整性校验失败。')
        for name, expected in state.get('journal_hashes', {}).items():
            if name not in ('journal.json', 'journal.json.wal'):
                raise ValueError('双轨蜂群日志记录无效。')
            log = path.parent / name
            if log.is_symlink() or not log.is_file() or _digest_file(log) != expected:
                raise ValueError('双轨蜂群日志校验失败，无法继续恢复。')
        return state

    def save(self, state: dict) -> None:
        folder = self.run_dir(state['run_id'])
        folder.mkdir(parents=True, exist_ok=True)
        state['updated_at'] = datetime.now(timezone.utc).isoformat()
        state['journal_hashes'] = {
            name: _digest_file(folder / name)
            for name in ('journal.json', 'journal.json.wal')
            if (folder / name).is_file()
        }
        data = {**state, 'state_hash': engine.digest(state)}
        tmp = folder / 'state.json.tmp'
        tmp.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False), encoding='utf-8')
        os.replace(tmp, folder / 'state.json')


def public_result(state: dict) -> dict:
    return {
        key: copy.deepcopy(state.get(key))
        for key in (
            'schema_version', 'run_id', 'status', 'review', 'history', 'swarm_panel',
            'provenance', 'pending', 'events', 'runtime', 'created_at', 'updated_at', 'error', 'mock_mode',
        )
    }


async def execute_run(state: dict, store: Store, *, model_config: dict | None = None, api_key: str | None = None,
                      mock_mode: bool = False, token_budget: int = 24000, answer: dict | None = None):
    run_workflow, AgentBackend, AgentResult, BudgetLedger, WorkflowAborted, ProgressEvent = _sdk()
    previous_events = list(state.get('events', []))
    pending = None

    def receive(event, source='openjiuwen-swarm-engine'):
        obj = {key: value for key, value in asdict(event).items() if value is not None}
        obj.update({'run_id': state['run_id'], 'workflow_name': 'lunheng_agentic_swarm', 'source': source})
        previous_events.append(obj)

    class OpenJiuwenSwarmBackend(AgentBackend):
        """Real WorkSwarm AgentBackend supporting parallel agent(), verify(), BudgetLedger & human WAL."""

        def __init__(self):
            super().__init__()
            self.sessions = set()

        def _bill(self, tokens: int) -> None:
            if tokens <= 0:
                return
            for ledger in (self.budget, self.workflow_budget):
                if ledger is not None:
                    ledger.add(tokens)

        async def run(self, prompt, opts, schema_json, *, call_key=None):
            if mock_mode:
                structured, tokens = _mock_agent_response(prompt, opts or {})
                self._bill(tokens)
                return AgentResult(text=json.dumps(structured, ensure_ascii=False), structured=structured, tokens=tokens)
            if not model_config or not api_key:
                return AgentResult(skipped=True, tokens=0)
            try:
                structured, text, tokens = await _call_remote_json(prompt, schema_json, model_config, api_key)
                self._bill(tokens)
                if schema_json is not None and structured is None:
                    return AgentResult(skipped=True, tokens=tokens)
                return AgentResult(text=text, structured=structured, tokens=tokens)
            except Exception:
                return AgentResult(skipped=True, tokens=0)

        async def open_session(self, *, kind, instructions, opts, fork_data=None, member_name=None):
            if kind != 'human':
                raise RuntimeError('Only human interactive sessions are enabled.')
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
            state['swarm_panel'] = copy.deepcopy(payload.get('swarm_panel'))
            pending = {
                'correlation_id': correlation_id,
                'question': payload['question'],
                'questions': payload['questions'],
            }
            if answer is None:
                receive(ProgressEvent(kind='human_prompt', label=(opts or {}).get('label'),
                                      correlation_id=correlation_id, prompt=payload['question']),
                        'lunheng-swarm-backend')
                raise WorkflowAborted(reason='pause')
            if answer['correlation_id'] != correlation_id:
                raise ValueError('作者回应轮次与恢复运行不一致。')
            result = json.dumps({'response': answer['response'], 'input': answer['document']}, ensure_ascii=False)
            receive(ProgressEvent(kind='human_replied', label=(opts or {}).get('label'),
                                  correlation_id=correlation_id, answer=answer['response']),
                    'lunheng-swarm-backend')
            return AgentResult(text=result, tokens=0)

        async def close_session(self, session_id):
            self.sessions.discard(session_id)

        async def aclose(self):
            self.sessions.clear()

    folder = store.run_dir(state['run_id'])
    journal = folder / 'journal.json'
    args = {
        'document': state['document'],
        'initial_review': state.get('initial_review'),
        'model_name': ('offline-fixture' if mock_mode else
                       (model_config or {}).get('model') or state.get('model_name') or (state.get('swarm_panel') or {}).get('model')),
    }
    session_ledger = BudgetLedger(total=int(token_budget))
    run_ledger = BudgetLedger(total=int(token_budget))
    try:
        output = await run_workflow(
            str(FLOW),
            args=args,
            backend=OpenJiuwenSwarmBackend(),
            strict=True,
            journal_path=str(journal),
            resume=str(journal) if journal.exists() else None,
            wal_path=str(folder / 'journal.json.wal'),
            run_id=state['run_id'],
            progress_sink=receive,
            budget=session_ledger,
            workflow_budget=run_ledger,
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
            state['status'] = 'failed'
            state['error'] = '双轨蜂群工作流异常中断。'
            raise RuntimeError('双轨蜂群工作流异常中断。') from exc
        state['status'] = 'awaiting_author'
        state['pending'] = pending
        receive(ProgressEvent(kind='workflow_paused', message='等待作者结合蜂群证据与分歧论点提交补证。'), 'lunheng-host')
    except Exception as exc:
        state['status'] = 'failed'
        state['error'] = '工作流执行失败：' + type(exc).__name__
        state['pending'] = None
        raise
    finally:
        state['events'] = previous_events
        store.save(state)
    return public_result(state)


def handle(request: dict, root: str):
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
                    items.append({
                        'run_id': state['run_id'],
                        'status': state['status'],
                        'created_at': state['created_at'],
                        'updated_at': state['updated_at'],
                        'title': state['document']['manuscript'].get('title', '未命名稿件'),
                        'model': (state.get('swarm_panel') or {}).get('model'),
                    })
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
            'schema_version': SCHEMA,
            'run_id': 'lhs_' + uuid.uuid4().hex,
            'status': 'running',
            'document': copy.deepcopy(document),
            'document_hash': engine.digest(document),
            'script_hash': _digest_file(FLOW),
            'source_provenance': request.get('provenance'),
            'provenance': request.get('provenance'),
            'created_at': now,
            'updated_at': now,
            'events': [],
            'history': [],
            'runtime': runtime_info(),
            'review': None,
            'swarm_panel': None,
            'pending': None,
            'mock_mode': bool(request.get('mock_mode', False)),
            'model_name': (request.get('model_config') or {}).get('model'),
            'token_budget': int(request.get('token_budget') or 24000),
        }
        store.save(state)
        api_key = os.environ.get('LUNHENG_SWARM_API_KEY')
        return asyncio.run(execute_run(
            state, store,
            model_config=request.get('model_config'),
            api_key=api_key,
            mock_mode=bool(request.get('mock_mode', False)),
            token_budget=int(request.get('token_budget') or 24000),
        ))
    if operation != 'resume':
        raise ValueError('不支持的工作流操作。')
    folder = store.run_dir(request.get('run_id'))
    if not folder.is_dir():
        raise ValueError('工作流运行记录不存在。')
    from filelock import FileLock, Timeout
    try:
        with FileLock(str(folder / 'reply.lock'), timeout=1):
            state = store.load(request['run_id'])
            if state['status'] != 'awaiting_author':
                raise ValueError('此工作流当前未等待作者回应。')
            if state.get('script_hash') != _digest_file(FLOW):
                raise ValueError('双轨工作流代码已变化，请使用原版本恢复或新建运行。')
            if request.get('correlation_id') != state['pending']['correlation_id']:
                raise ValueError('作者回应轮次不匹配。')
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
            answer = {
                'correlation_id': request['correlation_id'],
                'response': response,
                'document': document,
                'provenance': provenance,
            }
            return asyncio.run(execute_run(
                state, store,
                model_config=request.get('model_config'),
                api_key=os.environ.get('LUNHENG_SWARM_API_KEY'),
                mock_mode=bool(state.get('mock_mode', False)),
                token_budget=state.get('token_budget', 24000),
                answer=answer,
            ))
    except Timeout as exc:
        raise ValueError('本轮作者回应正在处理，请稍后查看运行结果。') from exc


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--storage-root', required=True)
    args = parser.parse_args()
    capture = io.StringIO()
    real_stdout = sys.stdout
    try:
        raw = sys.stdin.read(MAX_STATE_BYTES + 1)
        if len(raw) > MAX_STATE_BYTES:
            raise ValueError('工作流请求过大。')
        request = json.loads(raw.lstrip('\ufeff'))
        with redirect_stdout(capture), redirect_stderr(capture):
            result = handle(request, args.storage_root)
        packet = {'ok': True, 'result': result}
    except ValueError as exc:
        packet = {'ok': False, 'error': {'type': 'ValueError', 'message': str(exc)}}
    except Exception as exc:
        packet = {'ok': False, 'error': {'type': type(exc).__name__, 'message': f'双轨蜂群运行失败（{type(exc).__name__}）；请检查模型配置与预算设置。'}}
    real_stdout.write(json.dumps(packet, ensure_ascii=False, allow_nan=False))
    real_stdout.flush()


if __name__ == '__main__':
    main()
