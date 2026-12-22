# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Isolated IPC adapter for the real WorkSwarm SwarmFlow engine.

The web application retains its own pinned Core. The worker interpreter must
contain workswarm 0.2.7 and its openjiuwen 0.1.19 dependency. No SDK modules are
imported into this process; deterministic checks are never labelled LLM agents.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
from functools import lru_cache
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SWARMFLOW_SOURCE = Path(__file__).parent / 'swarmflow' / 'lunheng_review_flow.py'
RUN_ID = re.compile(r'^lh_[a-f0-9]{32}$')


def _python(executable=None) -> Path:
    if executable:
        return Path(executable).expanduser().resolve()
    configured = os.environ.get('LUNHENG_WORKSWARM_PYTHON')
    if configured:
        return Path(configured).expanduser().resolve()
    # Packaged Windows Portable / NSIS runtime sits beside source/ as runtime/python.exe
    portable_runtime = ROOT.parent / 'runtime'
    if (portable_runtime / 'portable-runtime.json').is_file():
        portable_py = portable_runtime / ('python.exe' if os.name == 'nt' else 'python')
        if portable_py.is_file():
            return portable_py.resolve()
    py_rel = 'Scripts/python.exe' if os.name == 'nt' else 'bin/python'
    for base in (
        ROOT / '.workswarm-venv',
        ROOT.parent / '_wsenv',
        ROOT.parent.parent / 'demo' / '.workswarm-venv',
        ROOT.parent.parent / '_wsenv',
    ):
        candidate = base / py_rel
        if candidate.is_file():
            return candidate.resolve()
    return ROOT / '.workswarm-venv' / py_rel


def _request(payload: dict, storage_root: Path, python_executable=None) -> Any:
    interpreter = _python(python_executable)
    if not interpreter.is_file():
        raise RuntimeError('WorkSwarm 独立运行环境未安装；请配置 LUNHENG_WORKSWARM_PYTHON。')
    env = dict(os.environ)
    env['PYTHONIOENCODING'] = 'utf-8'
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    # This rule-only orchestration never needs a model credential.
    for key in list(env):
        if key.upper().endswith(('API_KEY', 'API_TOKEN', 'ACCESS_TOKEN')):
            env.pop(key, None)
    try:
        proc = subprocess.run(
            [str(interpreter), '-B', '-X', 'utf8', '-m', 'prototype.swarm_worker', '--storage-root', str(storage_root)],
            input=json.dumps(payload, ensure_ascii=False, allow_nan=False), text=True,
            encoding='utf-8', capture_output=True, timeout=180, cwd=ROOT, env=env,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError('WorkSwarm 执行超时；可查看已保存的运行记录。') from exc
    try:
        packet = json.loads(proc.stdout)
    except (ValueError, TypeError) as exc:
        # Never surface SDK stderr (it may include document content).
        raise RuntimeError('WorkSwarm 子进程返回了无效结果；请检查独立运行环境。') from exc
    if not packet.get('ok'):
        error = packet.get('error', {})
        if error.get('type') == 'ValueError':
            raise ValueError(error.get('message', 'WorkSwarm 请求无效。'))
        raise RuntimeError(error.get('message', 'WorkSwarm 执行失败。'))
    return packet['result']


@lru_cache(maxsize=4)
def _probe(interpreter: str) -> dict:
    try:
        return _request({'operation': 'status'}, ROOT / '.local' / 'workswarm', interpreter)
    except (RuntimeError, ValueError) as exc:
        return {'available': False, 'reason': str(exc), 'model_calls': 0}


def runtime_status(python_executable=None, *, refresh=False) -> dict:
    """Probe installed distributions plus a real engine import in the worker."""
    if refresh:
        _probe.cache_clear()
    return dict(_probe(str(_python(python_executable))))


class WorkSwarmRunner:
    """Persisted local workflow runs; SDK execution is always in a subprocess.

    storage_root / python_executable are administrator/test configuration, never
    accepted from an HTTP request. The default location is demo/.local/workswarm.
    """

    def __init__(self, storage_root=None, python_executable=None, *, store_dir=None):
        if storage_root is not None and store_dir is not None:
            raise ValueError('只允许设置一个工作流存储根目录。')
        self.storage_root = Path(storage_root or store_dir or ROOT / '.local' / 'workswarm').resolve()
        self.python_executable = python_executable

    def _call(self, operation, **kwargs):
        if 'run_id' in kwargs and not RUN_ID.fullmatch(str(kwargs['run_id'])):
            raise ValueError('工作流运行编号无效。')
        return _request({'operation': operation, **kwargs}, self.storage_root, self.python_executable)

    def start(self, document, provenance=None):
        return self._call('start', document=document, provenance=provenance)

    def resume(self, run_id, correlation_id, response, document=None, provenance=None):
        return self._call('resume', run_id=run_id, correlation_id=correlation_id,
                          response=response, document=document, provenance=provenance)

    def get(self, run_id):
        return self._call('get', run_id=run_id)

    def list(self):
        return self._call('list')


AGENTIC_RUN_ID = re.compile(r'^lhs_[a-f0-9]{32}$')


class AgenticSwarmRunner:
    """Dual-track WorkSwarm runner: deterministic baseline + parallel blind agents + verify() veto + human WAL."""

    def __init__(self, storage_root=None, python_executable=None):
        self.storage_root = Path(storage_root or ROOT / '.local' / 'workswarm_agentic').resolve()
        self.python_executable = python_executable

    def _request_agentic(self, payload: dict, *, api_key: str | None = None) -> Any:
        interpreter = _python(self.python_executable)
        if not interpreter.is_file():
            raise RuntimeError('WorkSwarm 独立运行环境未安装；请配置 LUNHENG_WORKSWARM_PYTHON。')
        env = dict(os.environ)
        env['PYTHONIOENCODING'] = 'utf-8'
        env['PYTHONDONTWRITEBYTECODE'] = '1'
        for key in list(env):
            if key.upper().endswith(('API_KEY', 'API_TOKEN', 'ACCESS_TOKEN')):
                env.pop(key, None)
        if isinstance(api_key, str) and api_key.strip():
            # Passed strictly in child process environment, never persisted to disk.
            env['LUNHENG_SWARM_API_KEY'] = api_key.strip()
        try:
            proc = subprocess.run(
                [str(interpreter), '-B', '-X', 'utf8', '-m', 'prototype.swarm_agentic_worker',
                 '--storage-root', str(self.storage_root)],
                input=json.dumps(payload, ensure_ascii=False, allow_nan=False),
                text=True, encoding='utf-8', capture_output=True, timeout=240, cwd=ROOT, env=env,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
            )
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError('双轨协同蜂群执行超时；可查看已保存的运行记录。') from exc
        raw_out = (proc.stdout or '').strip()
        try:
            packet = json.loads(raw_out)
        except (ValueError, TypeError) as exc:
            # openJiuwen SDK loggers may emit plain INFO lines to stdout before the JSON packet.
            json_lines = [line.strip() for line in raw_out.splitlines() if line.strip().startswith('{')]
            if not json_lines:
                raise RuntimeError('双轨协同蜂群子进程返回无效结果；请检查 WorkSwarm 独立运行环境。') from exc
            try:
                packet = json.loads(json_lines[-1])
            except (ValueError, TypeError) as exc2:
                raise RuntimeError('双轨协同蜂群子进程返回无效结果；请检查 WorkSwarm 独立运行环境。') from exc2
        if not packet.get('ok'):
            error = packet.get('error', {})
            if error.get('type') == 'ValueError':
                raise ValueError(error.get('message', '双轨协同蜂群请求无效。'))
            raise RuntimeError(error.get('message', '双轨协同蜂群执行失败。'))
        return packet['result']

    def status(self):
        return self._request_agentic({'operation': 'status'})

    def start(self, document, provenance=None, *, model_config=None, api_key=None, token_budget=64000, mock_mode=False):
        return self._request_agentic(
            {
                'operation': 'start',
                'document': document,
                'provenance': provenance,
                'model_config': model_config,
                'token_budget': token_budget,
                'mock_mode': bool(mock_mode),
            },
            api_key=api_key,
        )

    def resume(self, run_id, correlation_id, response, document=None, provenance=None, *, model_config=None, api_key=None):
        if not AGENTIC_RUN_ID.fullmatch(str(run_id)):
            raise ValueError('双轨蜂群运行编号无效。')
        return self._request_agentic(
            {
                'operation': 'resume',
                'run_id': run_id,
                'correlation_id': correlation_id,
                'response': response,
                'document': document,
                'provenance': provenance,
                'model_config': model_config,
            },
            api_key=api_key,
        )

    def get(self, run_id):
        if not AGENTIC_RUN_ID.fullmatch(str(run_id)):
            raise ValueError('双轨蜂群运行编号无效。')
        return self._request_agentic({'operation': 'get', 'run_id': run_id})

    def list(self):
        return self._request_agentic({'operation': 'list'})
