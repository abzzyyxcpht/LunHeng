# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Zero-LLM openJiuwen Workflow graph runner for deterministic multi-stage pipelines."""
from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import time
from typing import Any, Callable


def _run_coro(coro):
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


def _out_digest(out: Any) -> str:
    if isinstance(out, dict) and out.get('result_sha256'):
        return str(out['result_sha256'])
    return _digest(out)


def _digest(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, default=str, separators=(',', ':'))
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


def run_stage_workflow(
    workflow_id: str,
    stages: list[tuple[str, Callable[[], Any]]],
    *,
    workflow_version: str = '1.0',
) -> dict[str, Any]:
    """Execute synchronous deterministic stages as ordered openJiuwen Workflow nodes.

    Each stage runs its real Python callable once inside a WorkflowComponent node.
    No LLM client is constructed and no network request is made by this runner.
    """
    if not workflow_id or not isinstance(workflow_id, str):
        raise ValueError('workflow_id 必须为非空字符串。')
    clean: list[tuple[str, Callable[[], Any]]] = []
    seen: set[str] = set()
    for name, fn in stages:
        if not isinstance(name, str) or not name or name in seen or not callable(fn):
            raise ValueError('阶段名称必须唯一非空且回调可调用。')
        seen.add(name)
        clean.append((name, fn))
    if not clean:
        raise ValueError('至少需要一个工作流阶段。')

    try:
        from openjiuwen.core.workflow import Workflow, WorkflowCard, WorkflowComponent, Start, End, create_workflow_session
    except ImportError as exc:
        trace = []
        outputs = {}
        for index, (name, fn) in enumerate(clean, start=1):
            t0 = time.perf_counter()
            out = fn()
            outputs[name] = out
            trace.append({
                'node': name,
                'index': index,
                'duration_ms': round((time.perf_counter() - t0) * 1000.0, 2),
                'output_sha256': _out_digest(out),
                'status': 'ok',
            })
        return {
            'engine': 'offline-sequential-fallback',
            'sdk': 'openjiuwen.core.workflow (unavailable)',
            'fallback_reason': type(exc).__name__,
            'workflow_id': workflow_id,
            'workflow_version': workflow_version,
            'session_id': None,
            'trace_id': None,
            'node_count': len(trace),
            'node_trace': trace,
            'llm_called': False,
            'model_calls': 0,
            'outputs': outputs,
        }

    outputs: dict[str, Any] = {}
    node_trace: list[dict[str, Any]] = []
    original_errors: list[Exception] = []
    components: list[Any] = []

    class _StageComponent(WorkflowComponent):
        def __init__(self, index: int, node_name: str, callback: Callable[[], Any]):
            super().__init__()
            self.index = index
            self.node_name = node_name
            self.callback: Callable[[], Any] | None = callback

        async def invoke(self, inputs, session, context):
            t0 = time.perf_counter()
            cb = self.callback
            if cb is None:
                raise RuntimeError('阶段回调已被释放。')
            try:
                out = cb()
            except Exception as exc:
                original_errors.append(exc)
                raise
            outputs[self.node_name] = out
            node_trace.append({
                'node': self.node_name,
                'index': self.index,
                'duration_ms': round((time.perf_counter() - t0) * 1000.0, 2),
                'output_sha256': _out_digest(out),
                'status': 'ok',
            })
            return {'ack': json.dumps({'node': self.node_name, 'index': self.index}, ensure_ascii=False)}

    async def _invoke():
        flow = Workflow(WorkflowCard(id=workflow_id, version=workflow_version, name=workflow_id))
        flow.set_start_comp('start', Start(), inputs_schema={'run_id': '${run_id}'})
        prev = 'start'
        for index, (name, fn) in enumerate(clean, start=1):
            comp = _StageComponent(index, name, fn)
            components.append(comp)
            flow.add_workflow_comp(name, comp, inputs_schema={'run_id': '${start.run_id}'})
            flow.add_connection(prev, name)
            prev = name
        flow.set_end_comp('end', End(), inputs_schema={'final_ack': f'${{{prev}.ack}}'})
        flow.add_connection(prev, 'end')
        session = create_workflow_session()
        session_id = session.get_session_id()
        trace_id = session.get_trace_id()
        try:
            await flow.invoke({'run_id': workflow_id}, session)
        finally:
            for comp in components:
                comp.callback = None
        return session_id, trace_id

    try:
        session_id, trace_id = _run_coro(_invoke())
    except Exception:
        for comp in components:
            comp.callback = None
        if original_errors:
            raise original_errors[0]
        raise
    return {
        'engine': 'openjiuwen-workflow',
        'sdk': 'openjiuwen.core.workflow.Workflow',
        'fallback_reason': None,
        'workflow_id': workflow_id,
        'workflow_version': workflow_version,
        'session_id': session_id,
        'trace_id': trace_id,
        'node_count': len(node_trace),
        'node_trace': node_trace,
        'llm_called': False,
        'model_calls': 0,
        'outputs': outputs,
    }
