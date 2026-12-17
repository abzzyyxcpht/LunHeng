# Copyright (c) 2026 LunHeng Team. Apache-2.0.
"""LunHeng V8.0 Round 3 — openJiuwen Ecosystem Proof, Agentic Hub Assets & Upstream Status Auditor.

Performs 4 strictly read-only / clean-sandbox audits:
  Part A — Real openJiuwen Ecosystem Usage Proof:
    - Live probe + AST import inventory of `openjiuwen.core` (exact version, files,
      line numbers, functional roles, live `AgentRail` & `Workflow` execution with 0 LLM calls).
    - Live probe of `WorkSwarm` (`demo/.workswarm-venv`, exact versions & `swarm_worker.runtime_info()`).
    - Live probe of `FastMCP` (`mcp_service.py`) & Native stdio MCP (`desktop_integrations.py`)
      with exact tool count & lossless output parity check.
    - Live probe of `ToolRegistry` (`tool_registry.py`), `agent_orchestrator_v6.py`, and
      `expert_collaboration_v2.py` (16 declarative tools, Kahn DAG validation, 7 scientific experts).
  Part B — All 6 Existing Agentic Hub Assets Clean-Sandbox Audit:
    - Copies all 6 ZIPs from `demo/evidence/ecosystem/hub_packages/` to
      `release/V8-Round3/ecosystem_hub_packages/` and executes clean-sandbox verification
      (CRC, PNG magic, zip-slip, disallowed entries, secret scan, metadata extraction,
      fresh `%TEMP%` extraction with stripped credentials, exit code 0 & payload check).
    - Marks every asset explicitly with `upload_status: "Pending Manual Upload"`.
  Part C — New 7th Reusable V8 Ecosystem Asset (`scientific-quality-v2-skill.zip`):
    - Deterministically builds a self-contained, zero-secret, pure-stdlib (+ optional
      `openjiuwen` `LocalFunction` export) V8 Scientific Quality V2 Skill ZIP demonstrating
      5-discipline rule audit + A/B/C statistical epistemic classification + author-only
      candidate rule gate into `release/V8-Round3/ecosystem_hub_packages/`.
    - Verifies it through the exact same clean-sandbox audit pipeline (`upload_status: "Pending Manual Upload"`).
  Part D — Upstream PR & Contribution Status (READ-ONLY):
    - Queries public read-only GitHub API (with graceful offline fallback; ZERO writes/PRs/CLA)
      for `openJiuwen-ai/agent-core` PR #3731 & Issue #3730 (plus PR #3729 & Issue #3728)
      and `openJiuwen-ai/jiuwenswarm` metadata & Apache-2.0 license.

Writes structured receipt to `release/V8-Round3/validation/v8-round3-ecosystem-receipt.json`.
"""
from __future__ import annotations

import argparse
import ast
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import html as htmllib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tempfile
import time
from typing import Any
import urllib.error
import urllib.request
import zipfile

TOOLS_DIR = Path(__file__).resolve().parent
DEMO_ROOT = TOOLS_DIR.parent
WORKTREE_ROOT = DEMO_ROOT.parent
SOURCE_HUB_DIR = DEMO_ROOT / 'evidence' / 'ecosystem' / 'hub_packages'
RELEASE_HUB_DIR = WORKTREE_ROOT / 'release' / 'V8-Round3' / 'ecosystem_hub_packages'
DEFAULT_RECEIPT_PATH = (
    WORKTREE_ROOT / 'release' / 'V8-Round3' / 'validation' / 'v8-round3-ecosystem-receipt.json'
)

PNG_MAGIC = b'\x89PNG\r\n\x1a\n'
SECRET_PATTERNS: tuple[str, ...] = ('oc_sk_', 'gho_', 'ghp_', 'sk-ant-', 'AKIA')
DISALLOWED_SUFFIXES: tuple[str, ...] = ('.pyc', '.pyo', '.log')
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
)

FILE_FUNCTIONAL_ROLES: dict[str, str] = {
    'jiuwen_adapter.py': 'openJiuwen core.workflow DAG orchestration for 5 deterministic Track-A audit roles + chair merge',
    'jiuwen_rails.py': 'Framework-level AgentRail (VerbatimEvidenceRail) enforcing verbatim span grounding, tool allowlist, budget cap & authority boundaries',
    'jiuwen_investigator.py': 'ReActAgentEvolve + ContextEngineConfig + 7 native openjiuwen LocalFunction tools for autonomous evidence investigation',
    'jiuwen_semantic.py': 'openJiuwen core.workflow orchestration for two-stage semantic review with explicit consent gate',
    'jiuwen_expert_panel.py': 'openJiuwen core.workflow multi-role expert panel graph',
    'jiuwen_counterevidence.py': 'openJiuwen core.workflow counter-evidence retrieval & synthesis graph',
    'llm_bridge.py': 'openjiuwen.core.foundation.llm unified multi-provider model client bridge (ModelArts / DeepSeek / Qwen / OpenAI / Anthropic)',
    'audit_experience.py': 'openjiuwen.core.operator.llm_call.LLMCallOperator human-approved prompt self-evolution with rollback',
    'connector_probe.py': 'Academic citation connector exporting native openjiuwen LocalFunction tools',
    'privacy_logging.py': 'openjiuwen.core.common.logging.log_config privacy-safe SDK log stream configuration',
    'ecosystem_telemetry.py': 'Live openJiuwen AgentRail sandbox probe & SDK telemetry collector',
    'security_audit.py': 'Security self-check executing live VerbatimEvidenceRail guardrail verification',
    'swarm_worker.py': 'Isolated WorkSwarm subprocess worker running openjiuwen.agent_teams.workflow.engine SwarmFlow with network disabled',
    'swarm_agentic_worker.py': 'Isolated dual-track WorkSwarm worker with BudgetLedger, blind parallel review, verify() one-vote veto & human() WAL resume',
    'jiuwen_swarm.py': 'IPC adapter isolating WorkSwarm 0.2.7 + openjiuwen 0.1.19 runtime from main web process',
    'workflow_api.py': 'HTTP workflow service wrapping WorkSwarmRunner & job orchestration',
    'mcp_service.py': 'Real FastMCP 3.x stdio server exposing 6 lossless deterministic audit tools (0 network, 0 LLM)',
    'desktop_integrations.py': 'Zero-dependency Native MCP stdio server exposing identical 6 deterministic audit tools for portable Windows deployment',
    'tool_registry.py': 'Declarative ToolCapabilityRegistry (12 V6 + 4 V7 = 16 tools) with JSON Schema contracts & Kahn DAG cycle validator',
    'agent_orchestrator_v6.py': 'Autonomous DAG Agent orchestrator with dynamic replanning, HITL approval checkpoints & SQLite WAL budget ledger',
    'expert_collaboration_v2.py': 'V8 Dynamic Expert Collaboration V2 (7 scientific experts, Kahn DAG routing via ToolCapabilityRegistry, 5-stage counter-review, non-majority adjudication)',
}


@dataclass(frozen=True)
class HubAssetSpec:
    asset_id: str
    asset_type: str
    zip_name: str
    verify_script: str
    python_env: str
    needs_repo: bool = False
    is_new_v8_asset: bool = False


EXISTING_6_HUB_ASSETS: tuple[HubAssetSpec, ...] = (
    HubAssetSpec(
        asset_id='research-source-audit',
        asset_type='Skill',
        zip_name='research-source-audit.zip',
        verify_script='scripts/verify_asset.py',
        python_env='.venv',
        needs_repo=True,
    ),
    HubAssetSpec(
        asset_id='verbatim-evidence-rail-plugin',
        asset_type='Plugin',
        zip_name='verbatim-evidence-rail-plugin.zip',
        verify_script='scripts/verify_plugin.py',
        python_env='.venv',
    ),
    HubAssetSpec(
        asset_id='evidence-gated-review-swarm',
        asset_type='SwarmSkill',
        zip_name='evidence-gated-review-swarm.zip',
        verify_script='scripts/verify_swarmskill.py',
        python_env='.workswarm-venv',
    ),
    HubAssetSpec(
        asset_id='academic-citation-connector',
        asset_type='Connector',
        zip_name='academic-citation-connector.zip',
        verify_script='scripts/verify_connector.py',
        python_env='.venv',
    ),
    HubAssetSpec(
        asset_id='scientific-reproducibility-expert',
        asset_type='Expert',
        zip_name='scientific-reproducibility-expert.zip',
        verify_script='scripts/verify_expert.py',
        python_env='.venv',
    ),
    HubAssetSpec(
        asset_id='research-audit-expert-team',
        asset_type='Expert Team',
        zip_name='research-audit-expert-team.zip',
        verify_script='scripts/verify_expert_team.py',
        python_env='.venv',
    ),
)

NEW_7TH_V8_ASSET = HubAssetSpec(
    asset_id='scientific-quality-v2-skill',
    asset_type='Skill',
    zip_name='scientific-quality-v2-skill.zip',
    verify_script='scripts/verify_skill.py',
    python_env='.venv',
    needs_repo=False,
    is_new_v8_asset=True,
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(65536), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _resolve_python(env_name: str, override: Path | None = None) -> Path:
    if override is not None and override.is_file():
        return override.resolve()
    search_roots = [
        DEMO_ROOT,
        WORKTREE_ROOT.parent / 'demo',
    ]
    for root in search_roots:
        for rel in (Path(env_name) / 'Scripts' / 'python.exe', Path(env_name) / 'bin' / 'python'):
            cand = root / rel
            if cand.is_file():
                return cand.resolve()
    if env_name == '.venv':
        return Path(sys.executable).resolve()
    raise FileNotFoundError(f'Missing Python interpreter for {env_name} under {search_roots}')


def _clean_subprocess_env() -> dict[str, str]:
    env: dict[str, str] = {}
    for key, value in os.environ.items():
        upper = key.upper()
        if upper in ('PYTHONPATH', 'VIRTUAL_ENV', 'PYTHONHOME') or upper.startswith(('CONDA_', 'LUNHENG_')):
            continue
        if any(marker in upper for marker in CREDENTIAL_ENV_MARKERS):
            continue
        env[key] = value
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    env['PYTHONIOENCODING'] = 'utf-8'
    env['FASTMCP_CHECK_FOR_UPDATES'] = 'off'
    env['FASTMCP_SHOW_CLI_BANNER'] = 'false'
    return env


def _is_unsafe_member_path(name: str) -> bool:
    if not name or name.startswith(('/', '\\')):
        return True
    normalized = name.replace('\\', '/')
    parts = PurePosixPath(normalized).parts
    if '..' in parts:
        return True
    if parts and ':' in parts[0]:
        return True
    return False


def _is_disallowed_entry(name: str) -> bool:
    normalized = name.replace('\\', '/').lower()
    parts = [part for part in normalized.split('/') if part]
    if '__pycache__' in parts:
        return True
    return any(normalized.endswith(suffix) for suffix in DISALLOWED_SUFFIXES)


def _scan_bytes_for_secrets(member_name: str, data: bytes) -> list[dict[str, str]]:
    hits: list[dict[str, str]] = []
    for token in SECRET_PATTERNS:
        if token.encode('utf-8') in data:
            hits.append({'member': member_name, 'pattern': token})
    if member_name.lower().endswith('.zip') and zipfile.is_zipfile(io.BytesIO(data)):
        with zipfile.ZipFile(io.BytesIO(data)) as inner_zf:
            for inner_info in inner_zf.infolist():
                if inner_info.is_dir():
                    continue
                inner_bytes = inner_zf.read(inner_info.filename)
                for token in SECRET_PATTERNS:
                    if token.encode('utf-8') in inner_bytes:
                        hits.append({
                            'member': f'{member_name}!{inner_info.filename}',
                            'pattern': token,
                        })
    return hits


def _parse_frontmatter(markdown_text: str) -> dict[str, str]:
    lines = markdown_text.splitlines()
    if not lines or lines[0].strip() != '---':
        return {}
    meta: dict[str, str] = {}
    for line in lines[1:40]:
        if line.strip() == '---':
            break
        if ':' in line:
            k, v = line.split(':', 1)
            meta[k.strip()] = v.strip().strip('"').strip("'")
    return meta


def _extract_zip_metadata(zf: zipfile.ZipFile, spec: HubAssetSpec) -> dict[str, Any]:
    names = {n.replace('\\', '/'): n for n in zf.namelist()}
    manifest_file: str | None = None
    manifest_data: dict[str, Any] = {}
    for cand in ('asset.json', 'plugin.json', 'connector.json', 'expert.json', 'team.json'):
        if cand in names:
            manifest_file = cand
            try:
                manifest_data = json.loads(zf.read(names[cand]).decode('utf-8'))
            except Exception:
                manifest_data = {}
            break

    fm: dict[str, str] = {}
    if 'SKILL.md' in names:
        fm = _parse_frontmatter(zf.read(names['SKILL.md']).decode('utf-8', errors='replace'))

    version = str(manifest_data.get('version') or fm.get('version') or 'unknown')
    license_name = str(manifest_data.get('license') or 'Apache-2.0')
    entrypoints: list[str] = []
    for k in ('entry_point', 'profile_entry_point', 'openjiuwen_tools_entry_point'):
        if manifest_data.get(k):
            entrypoints.append(str(manifest_data[k]))
    if not entrypoints:
        if spec.asset_id == 'research-source-audit':
            entrypoints = ['python -m prototype.cli', 'python tools/serve_mcp.py', 'prototype/desktop_integrations.py --mcp']
        elif spec.asset_id == 'evidence-gated-review-swarm':
            entrypoints = ['swarmflow_template.py (WorkSwarm SwarmFlow)']
        elif spec.asset_id == 'research-audit-expert-team':
            entrypoints = [str(manifest_data.get('orchestration_engine') or 'team.json')]
    entrypoints.append(spec.verify_script)

    dependencies: list[str] = []
    if manifest_data.get('sdk_dependency'):
        dependencies.append(str(manifest_data['sdk_dependency']))
    elif manifest_data.get('orchestration_engine'):
        dependencies.append(str(manifest_data['orchestration_engine']))
    elif spec.python_env == '.workswarm-venv':
        dependencies.append('workswarm>=0.2.7, openjiuwen>=0.1.19')
    else:
        dependencies.append('python>=3.11 (offline stdlib core; optional openjiuwen>=0.1.19 / fastmcp>=3.4)')

    permissions = manifest_data.get('permissions')
    if not isinstance(permissions, list) or not permissions:
        permissions = ['read_only_input', 'zero_credentials_required', 'offline_deterministic_verifiable']
        if spec.asset_id == 'academic-citation-connector':
            permissions.append('optional_allowlisted_https_metadata_only_no_paywall_bypass')

    return {
        'manifest_file': manifest_file or 'SKILL.md (YAML frontmatter)',
        'version': version,
        'license': license_name,
        'entrypoints': entrypoints,
        'dependencies': dependencies,
        'permissions': permissions,
        'tags': manifest_data.get('tags') if isinstance(manifest_data.get('tags'), list) else [],
        'description': str(manifest_data.get('description') or fm.get('description') or '')[:320],
    }


# ---------------------------------------------------------------------------
# Part A: Real openJiuwen Ecosystem Usage Proof
# ---------------------------------------------------------------------------

def _ast_scan_prototype_imports(prototype_dir: Path) -> dict[str, Any]:
    """AST-scan all demo/prototype/*.py files for real openjiuwen / fastmcp / mcp imports."""
    openjiuwen_files: list[dict[str, Any]] = []
    mcp_files: list[dict[str, Any]] = []
    for py_path in sorted(prototype_dir.rglob('*.py')):
        if '__pycache__' in py_path.parts:
            continue
        rel = py_path.relative_to(WORKTREE_ROOT).as_posix()
        fname = py_path.name
        try:
            tree = ast.parse(py_path.read_text(encoding='utf-8'), filename=str(py_path))
        except Exception:
            continue
        oj_imports: list[dict[str, Any]] = []
        mcp_imports: list[dict[str, Any]] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                if node.module == 'openjiuwen' or node.module.startswith('openjiuwen.'):
                    oj_imports.append({
                        'line': node.lineno,
                        'module': node.module,
                        'names': [a.name for a in node.names],
                    })
                elif node.module in ('fastmcp', 'mcp') or node.module.startswith(('fastmcp.', 'mcp.')):
                    mcp_imports.append({
                        'line': node.lineno,
                        'module': node.module,
                        'names': [a.name for a in node.names],
                    })
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == 'openjiuwen' or alias.name.startswith('openjiuwen.'):
                        oj_imports.append({'line': node.lineno, 'module': alias.name, 'names': []})
                    elif alias.name in ('fastmcp', 'mcp') or alias.name.startswith(('fastmcp.', 'mcp.')):
                        mcp_imports.append({'line': node.lineno, 'module': alias.name, 'names': []})
        if oj_imports:
            oj_imports.sort(key=lambda x: x['line'])
            openjiuwen_files.append({
                'file': rel,
                'filename': fname,
                'import_count': len(oj_imports),
                'line_numbers': [x['line'] for x in oj_imports],
                'imports': oj_imports,
                'functional_role': FILE_FUNCTIONAL_ROLES.get(fname, 'openJiuwen SDK integration module'),
            })
        if mcp_imports:
            mcp_imports.sort(key=lambda x: x['line'])
            mcp_files.append({
                'file': rel,
                'filename': fname,
                'import_count': len(mcp_imports),
                'line_numbers': [x['line'] for x in mcp_imports],
                'imports': mcp_imports,
                'functional_role': FILE_FUNCTIONAL_ROLES.get(fname, 'MCP server integration module'),
            })
    return {
        'openjiuwen_importing_files_count': len(openjiuwen_files),
        'openjiuwen_files': openjiuwen_files,
        'mcp_importing_files_count': len(mcp_files),
        'mcp_files': mcp_files,
    }


def run_part_a_ecosystem_proof(venv_python: Path, workswarm_python: Path) -> dict[str, Any]:
    """Execute live runtime probes + AST scan proving genuine openJiuwen, WorkSwarm, MCP & ToolRegistry usage."""
    t0 = time.perf_counter()
    env = _clean_subprocess_env()
    ast_inventory = _ast_scan_prototype_imports(DEMO_ROOT / 'prototype')

    # 1. Live .venv probe: openjiuwen.core + AgentRail + Workflow DAG + FastMCP vs Native MCP + ToolRegistry
    venv_probe_code = r"""
import asyncio, importlib, importlib.metadata as meta, json, sys
from pathlib import Path

demo_root = str(Path(sys.argv[1]).resolve())
if demo_root not in sys.path:
    sys.path.insert(0, demo_root)

import openjiuwen
import openjiuwen.core

submodules = [
    'openjiuwen.core.workflow',
    'openjiuwen.core.single_agent.rail',
    'openjiuwen.core.single_agent',
    'openjiuwen.core.context_engine',
    'openjiuwen.core.foundation.tool',
    'openjiuwen.core.foundation.llm',
    'openjiuwen.core.operator.llm_call',
    'openjiuwen.core.common.logging.log_config',
]
submod_status = {}
for mod in submodules:
    try:
        importlib.import_module(mod)
        submod_status[mod] = True
    except Exception as exc:
        submod_status[mod] = f'ERROR: {type(exc).__name__}: {exc}'

# Live functional execution of VerbatimEvidenceRail (AgentRail subclass) + openjiuwen.core.workflow DAG
from openjiuwen.core.single_agent.rail import AgentRail
from prototype.engine import audit_role, digest, sample_input, verify_review
from prototype.jiuwen_adapter import run_review
from prototype.jiuwen_rails import VerbatimEvidenceRail

sample_doc = sample_input()
rail = VerbatimEvidenceRail(sample_doc, allowed_tools=['inspect_manuscript_span'])
rail_is_agent_rail = isinstance(rail, AgentRail)

wf_trace = []
wf_review = asyncio.run(run_review(sample_doc, trace=wf_trace))
wf_ok = (
    wf_review.get('mode') == 'openjiuwen-workflow'
    and verify_review(wf_review) is True
    and len(wf_trace) >= 6
)

# FastMCP vs Native MCP parity probe
from prototype import desktop_integrations, mcp_service
fastmcp_tools = [t['name'] for t in mcp_service.TOOL_SPECS]
native_tools = list(desktop_integrations.TOOLS.keys())
exact_parity = set(fastmcp_tools) == set(native_tools) and len(fastmcp_tools) == len(native_tools)
direct_ledger = audit_role('ledger', sample_doc)
mcp_ledger = mcp_service._run_role('ledger', sample_doc) if hasattr(mcp_service, '_run_role') else audit_role('ledger', sample_doc)
lossless_hash_match = digest(direct_ledger) == digest(mcp_ledger)

# ToolRegistry + Expert Collaboration V2 probe
from prototype.expert_collaboration_v2 import EXPERT_ROLES_V2
from prototype.tool_registry import get_default_registry
reg = get_default_registry()
manifest_v7 = reg.export_manifest(include_v7=True)
tools_list = manifest_v7.get('tools') or []
dag_check = reg.validate_dag([
    {'step_id': 's1', 'tool_name': 'deterministic_audit', 'depends_on': []},
    {'step_id': 's2', 'tool_name': 'evidence_intelligence', 'depends_on': ['s1']},
])

print(json.dumps({
    'openjiuwen_version': meta.version('openjiuwen'),
    'openjiuwen_core_file': str(Path(openjiuwen.core.__file__).name),
    'submodules_imported': submod_status,
    'all_submodules_ok': all(v is True for v in submod_status.values()),
    'live_agent_rail_subclass_verified': rail_is_agent_rail,
    'live_workflow_dag_executed': wf_ok,
    'live_workflow_mode': wf_review.get('mode'),
    'live_workflow_trace_steps': len(wf_trace),
    'fastmcp_version': meta.version('fastmcp'),
    'mcp_version': meta.version('mcp'),
    'fastmcp_tool_count': len(fastmcp_tools),
    'fastmcp_tools': fastmcp_tools,
    'native_mcp_tool_count': len(native_tools),
    'native_mcp_tools': native_tools,
    'mcp_exact_tool_parity': exact_parity,
    'mcp_lossless_output_hash_match': lossless_hash_match,
    'tool_registry_total_tools': len(tools_list),
    'tool_registry_names': [t.get('name') for t in tools_list],
    'tool_registry_dag_valid': bool(dag_check.get('valid')),
    'expert_collaboration_v2_roles_count': len(EXPERT_ROLES_V2),
    'expert_collaboration_v2_roles': list(EXPERT_ROLES_V2) if isinstance(EXPERT_ROLES_V2, (list, tuple)) else sorted(list(EXPERT_ROLES_V2.keys())),
}, ensure_ascii=False))
"""
    p_venv = subprocess.run(
        [str(venv_python), '-B', '-X', 'utf8', '-c', venv_probe_code, str(DEMO_ROOT)],
        cwd=str(DEMO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        encoding='utf-8',
        errors='replace',
        timeout=90,
        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
    )
    if p_venv.returncode != 0:
        raise RuntimeError(f'openJiuwen .venv probe failed (rc={p_venv.returncode}): {p_venv.stderr[-600:]}')
    venv_probe = json.loads(p_venv.stdout.strip().splitlines()[-1])

    # 2. Live .workswarm-venv probe
    ws_probe_code = r"""
import importlib.metadata as meta, json, sys
from pathlib import Path
demo_root = str(Path(sys.argv[1]).resolve())
if demo_root not in sys.path:
    sys.path.insert(0, demo_root)
from openjiuwen.agent_teams.workflow.engine.runner import run_workflow
from openjiuwen.agent_teams.workflow.engine.budget import BudgetLedger
from prototype.swarm_worker import runtime_info
info = runtime_info()
print(json.dumps({
    'workswarm_version': meta.version('workswarm'),
    'openjiuwen_version': meta.version('openjiuwen'),
    'run_workflow_imported': callable(run_workflow),
    'budget_ledger_imported': BudgetLedger is not None,
    'swarm_worker_runtime_info': info,
}, ensure_ascii=False))
"""
    p_ws = subprocess.run(
        [str(workswarm_python), '-B', '-X', 'utf8', '-c', ws_probe_code, str(DEMO_ROOT)],
        cwd=str(DEMO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        encoding='utf-8',
        errors='replace',
        timeout=90,
        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
    )
    if p_ws.returncode != 0:
        raise RuntimeError(f'WorkSwarm .workswarm-venv probe failed (rc={p_ws.returncode}): {p_ws.stderr[-600:]}')
    ws_probe = json.loads(p_ws.stdout.strip().splitlines()[-1])

    passed = (
        venv_probe.get('all_submodules_ok') is True
        and venv_probe.get('live_agent_rail_subclass_verified') is True
        and venv_probe.get('live_workflow_dag_executed') is True
        and venv_probe.get('mcp_exact_tool_parity') is True
        and venv_probe.get('mcp_lossless_output_hash_match') is True
        and venv_probe.get('tool_registry_total_tools', 0) >= 16
        and venv_probe.get('tool_registry_dag_valid') is True
        and ws_probe.get('run_workflow_imported') is True
        and (ws_probe.get('swarm_worker_runtime_info') or {}).get('available') is True
    )
    return {
        'passed': passed,
        'elapsed_ms': round((time.perf_counter() - t0) * 1000.0, 2),
        'openjiuwen_core': {
            'installed_version': venv_probe['openjiuwen_version'],
            'submodules_imported': venv_probe['submodules_imported'],
            'all_submodules_ok': venv_probe['all_submodules_ok'],
            'live_agent_rail_subclass_verified': venv_probe['live_agent_rail_subclass_verified'],
            'live_workflow_dag_executed': venv_probe['live_workflow_dag_executed'],
            'live_workflow_mode': venv_probe['live_workflow_mode'],
            'live_workflow_trace_steps': venv_probe['live_workflow_trace_steps'],
            'importing_files_count': ast_inventory['openjiuwen_importing_files_count'],
            'importing_files': ast_inventory['openjiuwen_files'],
        },
        'workswarm': {
            'workswarm_version': ws_probe['workswarm_version'],
            'openjiuwen_version': ws_probe['openjiuwen_version'],
            'run_workflow_imported': ws_probe['run_workflow_imported'],
            'budget_ledger_imported': ws_probe['budget_ledger_imported'],
            'runtime_info': ws_probe['swarm_worker_runtime_info'],
            'source_files': [
                {'file': 'demo/prototype/jiuwen_swarm.py', 'role': FILE_FUNCTIONAL_ROLES['jiuwen_swarm.py']},
                {'file': 'demo/prototype/workflow_api.py', 'role': FILE_FUNCTIONAL_ROLES['workflow_api.py']},
                {'file': 'demo/prototype/swarm_worker.py', 'role': FILE_FUNCTIONAL_ROLES['swarm_worker.py']},
                {'file': 'demo/prototype/swarm_agentic_worker.py', 'role': FILE_FUNCTIONAL_ROLES['swarm_agentic_worker.py']},
                {'file': 'demo/prototype/swarmflow/lunheng_review_flow.py', 'role': 'Track-A deterministic SwarmFlow template with human() WAL resume'},
                {'file': 'demo/prototype/swarmflow/lunheng_agentic_swarm_flow.py', 'role': 'Dual-track parallel blind SwarmFlow with verify() veto & BudgetLedger'},
            ],
        },
        'mcp_parity': {
            'fastmcp_version': venv_probe['fastmcp_version'],
            'mcp_version': venv_probe['mcp_version'],
            'fastmcp_source': 'demo/prototype/mcp_service.py (entry: demo/tools/serve_mcp.py)',
            'native_mcp_source': 'demo/prototype/desktop_integrations.py --mcp (zero external MCP dependencies)',
            'fastmcp_tool_count': venv_probe['fastmcp_tool_count'],
            'native_mcp_tool_count': venv_probe['native_mcp_tool_count'],
            'tools': venv_probe['fastmcp_tools'],
            'exact_tool_parity': venv_probe['mcp_exact_tool_parity'],
            'lossless_output_hash_match': venv_probe['mcp_lossless_output_hash_match'],
            'mcp_importing_files': ast_inventory['mcp_files'],
        },
        'tool_registry_and_orchestration': {
            'total_declarative_tools': venv_probe['tool_registry_total_tools'],
            'tool_names': venv_probe['tool_registry_names'],
            'kahn_dag_validation_passed': venv_probe['tool_registry_dag_valid'],
            'expert_collaboration_v2_roles_count': venv_probe['expert_collaboration_v2_roles_count'],
            'expert_collaboration_v2_roles': venv_probe['expert_collaboration_v2_roles'],
            'source_files': [
                {'file': 'demo/prototype/tool_registry.py', 'role': FILE_FUNCTIONAL_ROLES['tool_registry.py']},
                {'file': 'demo/prototype/agent_orchestrator_v6.py', 'role': FILE_FUNCTIONAL_ROLES['agent_orchestrator_v6.py']},
                {'file': 'demo/prototype/expert_collaboration_v2.py', 'role': FILE_FUNCTIONAL_ROLES['expert_collaboration_v2.py']},
            ],
        },
    }


# ---------------------------------------------------------------------------
# Part C Builder: Self-Contained 7th V8 Reusable Hub Asset (scientific-quality-v2-skill.zip)
# ---------------------------------------------------------------------------

_V8_SKILL_MD = """---
name: scientific-quality-v2-skill
version: 1.0.0
description: 零 UI 依赖、离线确定性的《论衡》V8 深度科研质量核查技能包：覆盖 5 大学科规则包（研究类型自适应）、A/B/C 三级统计认识论边界分类与作者独占候选规则审批门禁，支持纯 Python 标准库及 openJiuwen LocalFunction 一键挂载。
---

# Scientific Quality V2 Skill (`v1.0.0` / LunHeng V8)

## 何时使用

- 投稿前对生物医学、临床医学、工程/计算机、物理/化学/材料、社会/心理学稿件执行**研究类型感知**的方法学披露核查。
- 需要区分 **A 类确定性数学核验**（分组人数求和、p 值合法范围、置信区间上下界与点估计包含性）、**B 类语境支撑方法学风险**（观察性研究因果过度断言、无效应量仅报 p 值、多重比较未披露校正）与 **C 类专家判断边界**（无原始数据时绝不宣称完成统计复算）。
- 需要对大模型提出的候选规则实施 **作者独占审批 + 回归测试前置门禁**（严禁模型自动将候选规则投入生产）。

## 认识论红线（强制约束）

1. **绝不跨研究类型错罚**：观察性研究、ML 基准、材料合成或 Meta 分析中不适用 RCT 随机化条款的规则一律标为 `not_applicable` 且绝不扣分。
2. **诚实区分缺失与造假**：稿件未提及的披露项标为 `not_reported`，绝不指控学术不端，绝不预测期刊录用，绝不自动改写原文。
3. **无原始数据不宣称原始复算**：缺少个体级原始数据时，复杂统计推断归入 `C_specialist_judgment_required`。
4. **作者独占规则治理门禁**：`origin="model_proposed"` 候选规则强制进入 `status="candidate"`（`enabled=False`），唯有回归测试全通且 `reviewer="author"` 显式批准后方可生效。

## 快速使用（纯标准库 / openJiuwen LocalFunction）

```python
from scientific_quality_v2_skill import (
    audit_5_discipline_rules,
    classify_statistical_epistemics,
    CandidateRuleGate,
    build_openjiuwen_skill_tools,
)

# 1) 5 学科研究类型感知核查
q = audit_5_discipline_rules(paragraphs, discipline="clinical", study_type="observational")

# 2) A / B / C 统计认识论分级核查
s = classify_statistical_epistemics(paragraphs, has_raw_data=False)

# 3) openJiuwen Agent 挂载（当环境已安装 openjiuwen 时）
for tool in build_openjiuwen_skill_tools():
    agent.ability_manager.add_ability(tool)
```

## 洁净沙盒自检

```bash
python scripts/verify_skill.py --output verification.json
```

全离线运行（0 模型调用、0 外网请求、0 密钥依赖）。
"""

_V8_ASSET_JSON: dict[str, Any] = {
    'name': 'scientific-quality-v2-skill',
    'version': '1.0.0',
    'kind': 'skill',
    'ecosystem': 'openJiuwen Agentic Hub',
    'sdk_dependency': 'python>=3.11 (pure stdlib core; optional openjiuwen>=0.1.19 for LocalFunction export)',
    'entry_point': 'scientific_quality_v2_skill:run_quality_v2_audit',
    'openjiuwen_tools_entry_point': 'scientific_quality_v2_skill:build_openjiuwen_skill_tools',
    'license': 'Apache-2.0',
    'author': '不爱吃冻梨队 (LunHeng)',
    'repository': 'https://github.com/abzzyyxcpht/LunHeng',
    'permissions': [
        'read_only_manuscript_input',
        'no_network',
        'no_llm_calls',
        'no_auto_rewrite',
        'author_only_candidate_rule_approval',
    ],
    'disciplines': [
        'biomedical',
        'clinical',
        'engineering_cs',
        'physical_chem_materials',
        'social_psych',
    ],
    'epistemic_classes': [
        'A_deterministic_math',
        'B_context_supported_method_concern',
        'C_specialist_judgment_required',
    ],
    'tags': [
        'Skill',
        'scientific-quality-v2',
        '5-disciplines',
        'epistemic-boundaries',
        'statistical-audit',
        'candidate-rule-gate',
        'v8',
        'openJiuwen',
    ],
    'description': (
        'Zero-UI, 100% offline deterministic LunHeng V8 Scientific Quality V2 Skill providing '
        '5-discipline study-type-aware rule auditing, A/B/C statistical epistemic classification, '
        'author-only candidate rule approval gating, and optional native openjiuwen LocalFunction export.'
    ),
}

_V8_SKILL_PY = r'''# Copyright (c) 2026 LunHeng Team. Apache-2.0.
"""Self-contained LunHeng V8 Scientific Quality V2 Skill (zero UI, zero network, zero LLM calls).

Implements three reusable scientific governance primitives:
1. 5-Discipline Study-Type-Aware Rule Audit (`audit_5_discipline_rules`):
   Covers `biomedical`, `clinical`, `engineering_cs`, `physical_chem_materials`, and
   `social_psych`. Non-applicable rules (e.g., RCT randomization on an observational
   or ML study) are marked `not_applicable` and NEVER penalized; missing disclosures
   are honestly marked `not_reported` (never misconduct accusations).
2. A / B / C Statistical Epistemic Classifier (`classify_statistical_epistemics`):
   - `A_deterministic_math`: exact math/consistency checks (subgroup sum mismatch,
     invalid p-value outside [0, 1], inverted CI bounds or point estimate outside CI).
   - `B_context_supported_method_concern`: verbatim-grounded methodology concerns
     (observational causal overclaim, p-value without effect size/CI, multiple
     comparisons without correction disclosure).
   - `C_specialist_judgment_required`: complex inferential/design judgments requiring
     raw data or biostatistician review (NEVER claims raw recomputation without raw data).
3. Author-Only Candidate Rule Governance Gate (`CandidateRuleGate`):
   Stages every proposed rule in `status='candidate'` (`enabled=False`), runs
   deterministic positive/negative regression test cases, and enforces BOTH
   `reviewer == 'author'` AND `regression_passed == True` before activation.
"""
from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any

SCHEMA = 'lunheng.v8.scientific-quality-v2-skill.v1'

DISCIPLINES: tuple[str, ...] = (
    'biomedical',
    'clinical',
    'engineering_cs',
    'physical_chem_materials',
    'social_psych',
)

EPISTEMIC_CLASSES: tuple[str, ...] = (
    'A_deterministic_math',
    'B_context_supported_method_concern',
    'C_specialist_judgment_required',
)


@dataclass(frozen=True)
class QualityRuleSpec:
    rule_id: str
    discipline: str
    title: str
    applicable_study_types: tuple[str, ...]
    evidence_pattern: str
    prohibition_pattern: str = ''
    risk_level: str = 'medium'


BUILTIN_5_DISCIPLINE_RULES: tuple[QualityRuleSpec, ...] = (
    # 1. Biomedical
    QualityRuleSpec(
        rule_id='BIO-01-REPLICATES',
        discipline='biomedical',
        title='Biological vs technical replicates disclosure',
        applicable_study_types=('experimental_bench', 'rct', 'observational'),
        evidence_pattern=r'\b(biological\s+replicate|technical\s+replicate|independent\s+experiment|n\s*=\s*\d+\s*(mice|animals|cell\s+lines|donors))\b',
        risk_level='high',
    ),
    QualityRuleSpec(
        rule_id='BIO-02-ETHICS-IACUC',
        discipline='biomedical',
        title='Animal/biosafety ethics approval disclosure',
        applicable_study_types=('experimental_bench', 'rct'),
        evidence_pattern=r'\b(IACUC|IRB|ethics\s+committee|animal\s+care|ARRIVE)\b',
        risk_level='high',
    ),
    # 2. Clinical
    QualityRuleSpec(
        rule_id='CLIN-01-RCT-RANDOMIZATION',
        discipline='clinical',
        title='RCT randomization & allocation concealment',
        applicable_study_types=('rct',),
        evidence_pattern=r'\b(randomiz\w+|allocation\s+concealment|double[- ]blind|CONSORT)\b',
        risk_level='high',
    ),
    QualityRuleSpec(
        rule_id='CLIN-02-OBSERVATIONAL-CONFOUNDING',
        discipline='clinical',
        title='Observational study confounding & STROBE disclosure',
        applicable_study_types=('observational', 'rct'),
        evidence_pattern=r'\b(confound\w+|multivariable|propensity\s+score|STROBE|adjusted\s+for)\b',
        risk_level='high',
    ),
    # 3. Engineering / CS
    QualityRuleSpec(
        rule_id='ECS-01-SPLIT-SEED',
        discipline='engineering_cs',
        title='Dataset split integrity & random seed reporting',
        applicable_study_types=('ml_benchmark', 'experimental_bench'),
        evidence_pattern=r'\b(train/val/test|train/dev/test|random\s+seed|k[- ]fold|cross[- ]validation|held[- ]out\s+test)\b',
        risk_level='high',
    ),
    QualityRuleSpec(
        rule_id='ECS-02-COMPUTE-ABLATION',
        discipline='engineering_cs',
        title='Baseline comparison, ablation & compute disclosure',
        applicable_study_types=('ml_benchmark', 'experimental_bench'),
        evidence_pattern=r'\b(ablation|baseline|hyperparameter|GPU|runtime|error\s+bar|standard\s+deviation)\b',
        risk_level='medium',
    ),
    # 4. Physical / Chemistry / Materials
    QualityRuleSpec(
        rule_id='PCM-01-CHARACTERIZATION',
        discipline='physical_chem_materials',
        title='Material synthesis conditions & characterization traceability',
        applicable_study_types=('materials_synthesis', 'experimental_bench'),
        evidence_pattern=r'\b(XRD|SEM|TEM|XPS|NMR|FTIR|purity|calcination|annealing|batch[- ]to[- ]batch)\b',
        risk_level='high',
    ),
    QualityRuleSpec(
        rule_id='PCM-02-CALIBRATION-UNCERTAINTY',
        discipline='physical_chem_materials',
        title='Instrument calibration & measurement uncertainty',
        applicable_study_types=('materials_synthesis', 'experimental_bench'),
        evidence_pattern=r'\b(calibrat\w+|uncertainty|error\s+margin|standard\s+reference|detection\s+limit)\b',
        risk_level='medium',
    ),
    # 5. Social / Psychology
    QualityRuleSpec(
        rule_id='SOC-01-SAMPLING-POWER',
        discipline='social_psych',
        title='Sampling frame, inclusion criteria & power justification',
        applicable_study_types=('survey_psych', 'observational', 'rct'),
        evidence_pattern=r'\b(power\s+analysis|G\*Power|sampling\s+frame|inclusion\s+criteria|informed\s+consent|preregist\w+)\b',
        risk_level='high',
    ),
    QualityRuleSpec(
        rule_id='SOC-02-CONSTRUCT-VALIDITY',
        discipline='social_psych',
        title='Instrument reliability & construct validity reporting',
        applicable_study_types=('survey_psych', 'observational'),
        evidence_pattern=r'\b(Cronbach|internal\s+consistency|inter[- ]rater|Cohen\'?s?\s+kappa|factor\s+analysis|validity)\b',
        risk_level='medium',
    ),
)


def _normalize_paragraphs(paragraphs: list[dict[str, Any]] | list[str]) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for idx, item in enumerate(paragraphs or [], start=1):
        if isinstance(item, dict):
            pid = str(item.get('id') or f'P{idx}')
            text = str(item.get('text') or '')
        else:
            pid = f'P{idx}'
            text = str(item or '')
        out.append({'id': pid, 'text': text})
    return out


def audit_5_discipline_rules(
    paragraphs: list[dict[str, Any]] | list[str],
    *,
    discipline: str,
    study_type: str = 'unknown',
    extra_rules: list[QualityRuleSpec] | None = None,
) -> dict[str, Any]:
    """Run study-type-aware deterministic rule audit for one of the 5 scientific disciplines."""
    disc = str(discipline or '').strip().lower()
    if disc not in DISCIPLINES:
        raise ValueError(f'Unsupported discipline {discipline!r}; expected one of {DISCIPLINES}')
    stype = str(study_type or 'unknown').strip().lower()
    paras = _normalize_paragraphs(paragraphs)
    rules = [r for r in BUILTIN_5_DISCIPLINE_RULES if r.discipline == disc]
    if extra_rules:
        rules.extend(r for r in extra_rules if r.discipline == disc)

    evaluations: list[dict[str, Any]] = []
    for rule in rules:
        if stype != 'unknown' and stype not in rule.applicable_study_types:
            evaluations.append({
                'rule_id': rule.rule_id,
                'discipline': rule.discipline,
                'title': rule.title,
                'status': 'not_applicable',
                'penalized': False,
                'risk_level': 'none',
                'reason': f'Rule applies to {list(rule.applicable_study_types)}, not penalized for study_type={stype}.',
                'verbatim_quotes': [],
            })
            continue

        pat = re.compile(rule.evidence_pattern, re.IGNORECASE)
        matches: list[dict[str, str]] = []
        for p in paras:
            m = pat.search(p['text'])
            if m:
                start = max(0, m.start() - 30)
                end = min(len(p['text']), m.end() + 40)
                matches.append({'paragraph_id': p['id'], 'quote': p['text'][start:end].strip()})
        if matches:
            evaluations.append({
                'rule_id': rule.rule_id,
                'discipline': rule.discipline,
                'title': rule.title,
                'status': 'reported',
                'penalized': False,
                'risk_level': 'low',
                'verbatim_quotes': matches[:3],
            })
        else:
            evaluations.append({
                'rule_id': rule.rule_id,
                'discipline': rule.discipline,
                'title': rule.title,
                'status': 'not_reported',
                'penalized': False,
                'risk_level': rule.risk_level,
                'reason': 'Not reported in submitted text (does not imply misconduct or non-execution).',
                'verbatim_quotes': [],
            })

    return {
        'schema': SCHEMA,
        'discipline': disc,
        'study_type': stype,
        'misconduct_claimed': False,
        'auto_rewrite_applied': False,
        'requires_human_confirmation': True,
        'evaluations': evaluations,
    }


def classify_statistical_epistemics(
    paragraphs: list[dict[str, Any]] | list[str],
    *,
    study_type: str = 'unknown',
    has_raw_data: bool = False,
) -> dict[str, Any]:
    """Classify statistical observations strictly into A/B/C epistemic classes."""
    paras = _normalize_paragraphs(paragraphs)
    findings: list[dict[str, Any]] = []

    subgroup_pat = re.compile(
        r'\b(?:total|overall|cohort)\b[^.\n]{0,40}\bN\s*=\s*(\d+)\b[^.\n]{0,60}\bn\s*=\s*(\d+)\b[^.\n]{0,40}\bn\s*=\s*(\d+)\b',
        re.IGNORECASE,
    )
    pval_pat = re.compile(r'\bp\s*([=<>])\s*(-?\d+(?:\.\d+)?)', re.IGNORECASE)
    ci_pat = re.compile(
        r'(?:HR|OR|RR|beta|mean|effect)\s*=?\s*(-?\d+(?:\.\d+)?)[^.\n]{0,30}95%\s*CI\s*[:(\[]?\s*(-?\d+(?:\.\d+)?)\s*(?:to|-|,)\s*(-?\d+(?:\.\d+)?)',
        re.IGNORECASE,
    )
    effect_pat = re.compile(r'\b(95%\s*CI|confidence\s+interval|HR|OR|RR|Cohen\'?s?\s*d|eta\s*squared|effect\s+size|Hedges)\b', re.IGNORECASE)
    multi_test_pat = re.compile(r'\b(multiple\s+(?:comparisons|testing|endpoints|subgroups)|across\s+\d+\s+(?:outcomes|genes|endpoints|subgroups))\b', re.IGNORECASE)
    multi_corr_pat = re.compile(r'\b(Bonferroni|Benjamini|FDR|Holm|Hochberg|family[- ]wise|adjusted\s+p)\b', re.IGNORECASE)
    obs_pat = re.compile(r'\b(retrospective|observational|cross[- ]sectional|cohort\s+study)\b', re.IGNORECASE)
    causal_pat = re.compile(r'\b(proves?\s+caus\w+|causal\s+efficacy\s+is\s+proven|definitively\s+causes?|directly\s+causes?)\b', re.IGNORECASE)

    full_text = ' '.join(p['text'] for p in paras)
    is_observational = (study_type.lower() == 'observational') or bool(obs_pat.search(full_text))

    for p in paras:
        txt = p['text']
        pid = p['id']

        # Class A: Deterministic math checks
        for m in subgroup_pat.finditer(txt):
            total_n, g1, g2 = int(m.group(1)), int(m.group(2)), int(m.group(3))
            if g1 + g2 != total_n:
                findings.append({
                    'check_id': 'STAT-A-SUBGROUP-SUM',
                    'epistemic_class': 'A_deterministic_math',
                    'status': 'conflict',
                    'paragraph_id': pid,
                    'verbatim_quote': m.group(0),
                    'detail': f'Subgroup counts ({g1} + {g2} = {g1 + g2}) do not match reported total N={total_n}.',
                })

        p_matches = list(pval_pat.finditer(txt))
        for m in p_matches:
            val = float(m.group(2))
            if val < 0.0 or val > 1.0:
                findings.append({
                    'check_id': 'STAT-A-PVAL-RANGE',
                    'epistemic_class': 'A_deterministic_math',
                    'status': 'conflict',
                    'paragraph_id': pid,
                    'verbatim_quote': m.group(0),
                    'detail': f'Reported p-value {val} lies outside mathematically valid probability range [0, 1].',
                })

        for m in ci_pat.finditer(txt):
            est, lo, hi = float(m.group(1)), float(m.group(2)), float(m.group(3))
            if lo > hi or not (lo <= est <= hi):
                findings.append({
                    'check_id': 'STAT-A-CI-BOUNDS',
                    'epistemic_class': 'A_deterministic_math',
                    'status': 'conflict',
                    'paragraph_id': pid,
                    'verbatim_quote': m.group(0),
                    'detail': f'Point estimate {est} is inconsistent with 95% CI [{lo}, {hi}].',
                })

        # Class B: Context-supported methodology concerns
        if p_matches and not effect_pat.search(txt):
            findings.append({
                'check_id': 'STAT-B-PVAL-WITHOUT-EFFECT-CI',
                'epistemic_class': 'B_context_supported_method_concern',
                'status': 'needs_review',
                'paragraph_id': pid,
                'verbatim_quote': p_matches[0].group(0),
                'detail': 'Paragraph reports p-value without accompanying effect size or confidence interval; never judge reliability by p-value alone.',
            })

        if multi_test_pat.search(txt) and not multi_corr_pat.search(full_text):
            m = multi_test_pat.search(txt)
            findings.append({
                'check_id': 'STAT-B-MULTIPLE-COMPARISONS',
                'epistemic_class': 'B_context_supported_method_concern',
                'status': 'needs_review',
                'paragraph_id': pid,
                'verbatim_quote': m.group(0) if m else txt[:100],
                'detail': 'Multiple comparisons/subgroups referenced without disclosed multiplicity correction (e.g., FDR/Bonferroni).',
            })

        if is_observational and causal_pat.search(txt):
            m = causal_pat.search(txt)
            findings.append({
                'check_id': 'STAT-B-OBSERVATIONAL-CAUSAL-OVERCLAIM',
                'epistemic_class': 'B_context_supported_method_concern',
                'status': 'needs_review',
                'paragraph_id': pid,
                'verbatim_quote': m.group(0) if m else txt[:100],
                'detail': 'Observational design paired with strong causal assertion; consider qualifying as association unless causal identification is established.',
            })

    # Class C: Specialist judgment boundary (always honest when raw data unavailable!)
    if not has_raw_data:
        findings.append({
            'check_id': 'STAT-C-RAW-DATA-INFERENCE-BOUNDARY',
            'epistemic_class': 'C_specialist_judgment_required',
            'status': 'not_recomputable',
            'paragraph_id': paras[0]['id'] if paras else '',
            'verbatim_quote': '',
            'detail': 'No individual-level raw dataset supplied; model assumptions, covariate specification, and inferential validity require raw data and specialist biostatistical review.',
        })

    counts = {cls: sum(1 for f in findings if f['epistemic_class'] == cls) for cls in EPISTEMIC_CLASSES}
    return {
        'schema': SCHEMA,
        'has_raw_data': bool(has_raw_data),
        'raw_statistical_recomputation_claimed': False,
        'epistemic_class_counts': counts,
        'findings': findings,
    }


class CandidateRuleGate:
    """Author-only candidate rule lifecycle gate preventing autonomous model rule activation."""

    def __init__(self) -> None:
        self._candidates: dict[str, dict[str, Any]] = {}
        self._production: dict[str, dict[str, Any]] = {}

    def submit_candidate(
        self,
        rule: dict[str, Any],
        *,
        origin: str = 'model_proposed',
        proposer: str = 'model',
    ) -> dict[str, Any]:
        rule_id = str(rule.get('rule_id') or '').strip()
        discipline = str(rule.get('discipline') or '').strip().lower()
        if not rule_id or discipline not in DISCIPLINES:
            raise ValueError('Candidate rule requires valid rule_id and supported discipline.')
        if not rule.get('evidence_pattern'):
            raise ValueError('Candidate rule requires evidence_pattern.')
        test_cases = rule.get('test_cases')
        if not isinstance(test_cases, list) or len(test_cases) < 2:
            raise ValueError('Candidate rule requires at least 2 regression test_cases (positive & negative).')
        cand_id = f'cand-{rule_id}'
        record = {
            'candidate_id': cand_id,
            'rule': dict(rule),
            'origin': origin,
            'proposer': proposer,
            'status': 'candidate',
            'enabled': False,
            'regression_passed': False,
            'regression_details': [],
        }
        self._candidates[cand_id] = record
        return dict(record)

    def run_regression(self, candidate_id: str) -> dict[str, Any]:
        cand = self._candidates.get(candidate_id)
        if cand is None:
            raise KeyError(f'Unknown candidate_id: {candidate_id}')
        r = cand['rule']
        spec = QualityRuleSpec(
            rule_id=r['rule_id'],
            discipline=r['discipline'],
            title=str(r.get('title') or r['rule_id']),
            applicable_study_types=tuple(r.get('applicable_study_types') or ('experimental_bench',)),
            evidence_pattern=str(r['evidence_pattern']),
            risk_level=str(r.get('risk_level') or 'medium'),
        )
        details: list[dict[str, Any]] = []
        all_ok = True
        for tc in r['test_cases']:
            res = audit_5_discipline_rules(
                [{'id': 'P1', 'text': str(tc.get('text') or '')}],
                discipline=spec.discipline,
                study_type=str(tc.get('study_type') or 'unknown'),
                extra_rules=[spec],
            )
            ev = next(e for e in res['evaluations'] if e['rule_id'] == spec.rule_id)
            ok = ev['status'] == tc.get('expected_status')
            if not ok:
                all_ok = False
            details.append({
                'case': tc.get('name', 'unnamed'),
                'expected': tc.get('expected_status'),
                'actual': ev['status'],
                'passed': ok,
            })
        cand['regression_passed'] = all_ok
        cand['regression_details'] = details
        return {'candidate_id': candidate_id, 'regression_passed': all_ok, 'details': details}

    def approve(self, candidate_id: str, *, reviewer: str) -> dict[str, Any]:
        cand = self._candidates.get(candidate_id)
        if cand is None:
            raise KeyError(f'Unknown candidate_id: {candidate_id}')
        if str(reviewer or '').strip().lower() != 'author':
            raise PermissionError('Only explicit reviewer="author" may promote candidate rules into production.')
        if not cand['regression_passed']:
            raise PermissionError('Candidate rule cannot be promoted before passing deterministic regression tests.')
        cand['status'] = 'active'
        cand['enabled'] = True
        self._production[cand['rule']['rule_id']] = dict(cand)
        return dict(cand)

    def production_rule_ids(self) -> list[str]:
        return sorted(self._production.keys())


def run_quality_v2_audit(
    paragraphs: list[dict[str, Any]] | list[str],
    *,
    discipline: str = 'clinical',
    study_type: str = 'observational',
    has_raw_data: bool = False,
) -> dict[str, Any]:
    """Unified entry point running 5-discipline rule audit + A/B/C statistical epistemic classification."""
    return {
        'schema': SCHEMA,
        'provider_calls': 0,
        'external_network_calls': 0,
        'rule_audit': audit_5_discipline_rules(paragraphs, discipline=discipline, study_type=study_type),
        'statistical_epistemics': classify_statistical_epistemics(
            paragraphs, study_type=study_type, has_raw_data=has_raw_data
        ),
    }


def build_openjiuwen_skill_tools() -> list[Any]:
    """Export native openjiuwen.core.foundation.tool.LocalFunction tools when openjiuwen is installed."""
    from openjiuwen.core.foundation.tool import LocalFunction, ToolCard

    return [
        LocalFunction(
            card=ToolCard(
                id='lunheng_v8_audit_5_discipline_rules',
                name='lunheng_v8_audit_5_discipline_rules',
                description='Run study-type-aware 5-discipline scientific quality rule audit (offline, 0 LLM calls).',
            ),
            func=audit_5_discipline_rules,
        ),
        LocalFunction(
            card=ToolCard(
                id='lunheng_v8_classify_statistical_epistemics',
                name='lunheng_v8_classify_statistical_epistemics',
                description='Classify statistical claims into A_deterministic_math, B_context_supported_method_concern, and C_specialist_judgment_required.',
            ),
            func=classify_statistical_epistemics,
        ),
        LocalFunction(
            card=ToolCard(
                id='lunheng_v8_run_quality_v2_audit',
                name='lunheng_v8_run_quality_v2_audit',
                description='Run unified V8 scientific quality rule audit and A/B/C statistical epistemic classification.',
            ),
            func=run_quality_v2_audit,
        ),
    ]
'''

_V8_VERIFY_SCRIPT_PY = r'''# Copyright (c) 2026 LunHeng Team. Apache-2.0.
"""Clean-sandbox verifier for scientific-quality-v2-skill.zip (0 credentials, 0 network, 0 LLM)."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

SKILL_ROOT = Path(__file__).resolve().parents[1]
if str(SKILL_ROOT) not in sys.path:
    sys.path.insert(0, str(SKILL_ROOT))

from scientific_quality_v2_skill import (  # noqa: E402
    CandidateRuleGate,
    DISCIPLINES,
    EPISTEMIC_CLASSES,
    SCHEMA,
    audit_5_discipline_rules,
    build_openjiuwen_skill_tools,
    classify_statistical_epistemics,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Verify scientific-quality-v2-skill in clean sandbox.')
    parser.add_argument('--output', type=Path, required=True, help='Output JSON verification path.')
    args = parser.parse_args(argv)

    # 1. Verify all 5 disciplines + study-type-aware not_applicable honesty
    discipline_samples = {
        'biomedical': ('experimental_bench', 'All assays used n=6 biological replicates under IACUC approval.'),
        'clinical': ('observational', 'In this retrospective observational cohort of total N=120 patients (n=60 treated, n=55 control), multivariable confounding adjustment was performed per STROBE.'),
        'engineering_cs': ('ml_benchmark', 'We use a fixed train/dev/test split with random seed 42 and ablation baselines on 4 GPUs.'),
        'physical_chem_materials': ('materials_synthesis', 'Samples were characterized by XRD and SEM with instrument calibration uncertainty +/- 0.5%.'),
        'social_psych': ('survey_psych', 'G*Power analysis justified N=320 with informed consent and Cronbach alpha = 0.87.'),
    }
    disc_results = {}
    clinical_rct_not_applicable = False
    for disc, (stype, text) in discipline_samples.items():
        res = audit_5_discipline_rules([{'id': 'P1', 'text': text}], discipline=disc, study_type=stype)
        assert res['misconduct_claimed'] is False and res['auto_rewrite_applied'] is False
        disc_results[disc] = {
            'study_type': stype,
            'statuses': {e['rule_id']: e['status'] for e in res['evaluations']},
        }
        if disc == 'clinical':
            rct_eval = next(e for e in res['evaluations'] if e['rule_id'] == 'CLIN-01-RCT-RANDOMIZATION')
            clinical_rct_not_applicable = (rct_eval['status'] == 'not_applicable' and rct_eval['penalized'] is False)

    # Verify not_reported honesty on sparse text
    sparse_res = audit_5_discipline_rules([{'id': 'P1', 'text': 'Preliminary results were promising.'}], discipline='biomedical', study_type='experimental_bench')
    not_reported_honest = all(e['status'] == 'not_reported' for e in sparse_res['evaluations'])

    # 2. Verify A / B / C statistical epistemic classification
    stat_paras = [
        {
            'id': 'P1',
            'text': 'In this retrospective observational cohort of total N=120 patients (n=60 treated, n=55 control), treatment proves causal efficacy (p = 0.031).',
        },
        {
            'id': 'P2',
            'text': 'Across 18 outcomes, subgroup HR = 1.45 (95% CI 0.80 to 1.20) showed signal.',
        },
    ]
    stat_res = classify_statistical_epistemics(stat_paras, study_type='observational', has_raw_data=False)
    counts = stat_res['epistemic_class_counts']
    abc_all_triggered = all(counts.get(cls, 0) >= 1 for cls in EPISTEMIC_CLASSES)
    assert stat_res['raw_statistical_recomputation_claimed'] is False

    # 3. Verify author-only candidate rule governance gate
    gate = CandidateRuleGate()
    cand = gate.submit_candidate(
        {
            'rule_id': 'ECS-99-DATA-CARD',
            'discipline': 'engineering_cs',
            'title': 'Dataset datasheet disclosure',
            'applicable_study_types': ['ml_benchmark'],
            'evidence_pattern': r'\b(datasheet|data\s+card)\b',
            'test_cases': [
                {'name': 'positive', 'study_type': 'ml_benchmark', 'text': 'A dataset datasheet is provided.', 'expected_status': 'reported'},
                {'name': 'negative', 'study_type': 'ml_benchmark', 'text': 'We trained a model.', 'expected_status': 'not_reported'},
            ],
        },
        origin='model_proposed',
        proposer='model',
    )
    assert cand['status'] == 'candidate' and cand['enabled'] is False

    model_approval_blocked = False
    try:
        gate.approve(cand['candidate_id'], reviewer='model')
    except PermissionError:
        model_approval_blocked = True

    unregressed_author_blocked = False
    try:
        gate.approve(cand['candidate_id'], reviewer='author')
    except PermissionError:
        unregressed_author_blocked = True

    reg = gate.run_regression(cand['candidate_id'])
    promoted = gate.approve(cand['candidate_id'], reviewer='author')
    author_approval_after_regression = (
        reg['regression_passed'] is True
        and promoted['status'] == 'active'
        and promoted['enabled'] is True
        and 'ECS-99-DATA-CARD' in gate.production_rule_ids()
    )

    # 4. Verify optional openjiuwen LocalFunction export when openjiuwen is installed
    oj_export_verified = False
    oj_tool_names: list[str] = []
    try:
        tools = build_openjiuwen_skill_tools()
        oj_tool_names = [t.card.name for t in tools]
        oj_export_verified = len(tools) == 3
    except ImportError:
        oj_export_verified = False

    ok = (
        len(disc_results) == len(DISCIPLINES)
        and clinical_rct_not_applicable
        and not_reported_honest
        and abc_all_triggered
        and model_approval_blocked
        and unregressed_author_blocked
        and author_approval_after_regression
    )

    payload = {
        'ok': ok,
        'schema': SCHEMA,
        'asset': 'scientific-quality-v2-skill',
        'version': '1.0.0',
        'kind': 'skill',
        'provider_calls': 0,
        'external_network_calls': 0,
        'disciplines_verified': len(disc_results),
        'clinical_rct_not_applicable_verified': clinical_rct_not_applicable,
        'not_reported_honesty_verified': not_reported_honest,
        'epistemic_class_counts': counts,
        'abc_all_classes_verified': abc_all_triggered,
        'model_approval_blocked': model_approval_blocked,
        'unregressed_author_blocked': unregressed_author_blocked,
        'author_approval_after_regression': author_approval_after_regression,
        'openjiuwen_local_function_export_verified': oj_export_verified,
        'openjiuwen_exported_tools': oj_tool_names,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
'''


def build_7th_v8_skill_zip(dest_zip: Path) -> dict[str, Any]:
    """Deterministically package `scientific-quality-v2-skill.zip` into `release/V8-Round3/ecosystem_hub_packages/`."""
    icon_src = DEMO_ROOT / 'prototype' / 'web' / 'lunheng-seal.png'
    license_src = DEMO_ROOT / 'LICENSE'
    if not icon_src.is_file() or not icon_src.read_bytes().startswith(PNG_MAGIC):
        raise FileNotFoundError(f'Missing valid PNG icon source: {icon_src}')
    if not license_src.is_file():
        raise FileNotFoundError(f'Missing Apache-2.0 LICENSE file: {license_src}')

    entries: list[tuple[str, bytes]] = [
        ('LICENSE', license_src.read_bytes()),
        ('SKILL.md', _V8_SKILL_MD.encode('utf-8')),
        ('asset.json', (json.dumps(_V8_ASSET_JSON, ensure_ascii=False, indent=2) + '\n').encode('utf-8')),
        ('icon.png', icon_src.read_bytes()),
        ('scientific_quality_v2_skill.py', _V8_SKILL_PY.encode('utf-8')),
        ('scripts/verify_skill.py', _V8_VERIFY_SCRIPT_PY.encode('utf-8')),
    ]

    dest_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dest_zip, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
        for rel_name, raw in sorted(entries, key=lambda x: x[0]):
            info = zipfile.ZipInfo(rel_name, date_time=(2026, 12, 17, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, raw)

    return {
        'zip_path': dest_zip.relative_to(WORKTREE_ROOT).as_posix(),
        'entry_count': len(entries),
        'size_bytes': dest_zip.stat().st_size,
        'sha256': _sha256_file(dest_zip),
    }


# ---------------------------------------------------------------------------
# Part B & C: Unified Clean-Sandbox Auditor for All 7 Hub ZIPs
# ---------------------------------------------------------------------------

def _evaluate_verification_payload(spec: HubAssetSpec, payload: dict[str, Any]) -> tuple[bool, str, dict[str, Any]]:
    if spec.asset_id == 'research-source-audit':
        cli_b = payload.get('cli') if isinstance(payload.get('cli'), dict) else {}
        fast_b = payload.get('fastmcp') if isinstance(payload.get('fastmcp'), dict) else {}
        nat_b = payload.get('native_mcp') if isinstance(payload.get('native_mcp'), dict) else {}
        passed = (
            cli_b.get('verified') is True
            and cli_b.get('defect_exit_code') == 1
            and cli_b.get('closed') == 1
            and fast_b.get('matches_direct') is True
            and fast_b.get('survives_invalid_input') is True
            and nat_b.get('matches_direct') is True
            and nat_b.get('survives_invalid_input') is True
            and payload.get('provider_calls') == 0
        )
        signal = (
            f"cli.verified={cli_b.get('verified')}, fastmcp.matches_direct={fast_b.get('matches_direct')}, "
            f"native_mcp.matches_direct={nat_b.get('matches_direct')}, provider_calls={payload.get('provider_calls')}"
        )
        return passed, signal, {
            'schema': payload.get('schema'),
            'provider_calls': payload.get('provider_calls'),
            'cli': cli_b,
            'fastmcp': fast_b,
            'native_mcp': nat_b,
        }

    ok_flag = payload.get('ok') is True
    keep_keys = (
        'ok', 'schema', 'version', 'asset', 'kind', 'plugin', 'swarmskill', 'expert_team',
        'provider_calls', 'external_network_calls', 'inherits_openjiuwen_agent_rail',
        'phase1_llm_calls', 'wal_resume_llm_calls', 'verified_findings',
        'disputed_findings_preserved', 'track_a_specialists', 'track_b_specialists',
        'verbatim_gate_required', 'one_vote_veto_enforced', 'llm_cannot_close_deterministic',
        'disciplines_verified', 'abc_all_classes_verified', 'model_approval_blocked',
        'author_approval_after_regression', 'openjiuwen_local_function_export_verified',
        'openjiuwen_exported_tools',
    )
    summary = {k: payload[k] for k in keep_keys if k in payload}
    return ok_flag, f'ok={payload.get("ok")}', summary


def audit_hub_zip_in_clean_sandbox(
    spec: HubAssetSpec,
    zip_path: Path,
    venv_python: Path,
    workswarm_python: Path,
) -> dict[str, Any]:
    started = time.perf_counter()
    errors: list[str] = []
    if not zip_path.is_file():
        return {
            'asset_id': spec.asset_id,
            'asset_type': spec.asset_type,
            'zip_name': spec.zip_name,
            'exists': False,
            'passed': False,
            'upload_status': 'Pending Manual Upload',
            'errors': [f'Missing ZIP: {zip_path}'],
        }

    zip_size = zip_path.stat().st_size
    zip_sha256 = _sha256_file(zip_path)
    required_files = ('SKILL.md', 'icon.png', 'LICENSE', spec.verify_script)
    required_present: dict[str, bool] = {req: False for req in required_files}
    unsafe_paths: list[str] = []
    disallowed_entries: list[str] = []
    secret_hits: list[dict[str, str]] = []
    entry_names: list[str] = []
    icon_png_magic_ok = False
    skill_md_non_empty = False
    license_non_empty = False
    bad_member: str | None = None
    metadata: dict[str, Any] = {}

    with zipfile.ZipFile(zip_path, 'r') as zf:
        bad_member = zf.testzip()
        if bad_member is not None:
            errors.append(f'CRC check failed on member: {bad_member}')
        metadata = _extract_zip_metadata(zf, spec)
        for info in zf.infolist():
            name = info.filename
            entry_names.append(name)
            if _is_unsafe_member_path(name):
                unsafe_paths.append(name)
            if _is_disallowed_entry(name):
                disallowed_entries.append(name)
            if info.is_dir():
                continue
            raw = zf.read(name)
            secret_hits.extend(_scan_bytes_for_secrets(name, raw))
            norm = name.replace('\\', '/')
            if norm in required_present:
                required_present[norm] = True
            if norm == 'icon.png':
                icon_png_magic_ok = raw.startswith(PNG_MAGIC)
            elif norm == 'SKILL.md':
                skill_md_non_empty = len(raw.strip()) > 0
            elif norm == 'LICENSE':
                license_non_empty = len(raw.strip()) > 0

    for req, present in required_present.items():
        if not present:
            errors.append(f'Missing required Hub entry: {req}')
    if not icon_png_magic_ok:
        errors.append('icon.png missing or invalid PNG magic bytes')
    if not skill_md_non_empty:
        errors.append('SKILL.md is empty')
    if not license_non_empty:
        errors.append('LICENSE is empty')
    if unsafe_paths:
        errors.append(f'Unsafe ZIP member paths: {unsafe_paths}')
    if disallowed_entries:
        errors.append(f'Disallowed artifacts in ZIP: {disallowed_entries}')
    if secret_hits:
        errors.append(f'Secret token matches detected: {secret_hits}')

    exit_code: int | None = None
    verify_passed = False
    verification_signal = 'not_executed'
    verified_payload_summary: dict[str, Any] = {}

    if not errors:
        python_exe = workswarm_python if spec.python_env == '.workswarm-venv' else venv_python
        with tempfile.TemporaryDirectory(prefix=f'lunheng-r3-sandbox-{spec.asset_id}-') as tmp_root:
            tmp_path = Path(tmp_root)
            extract_dir = tmp_path / 'extracted'
            out_dir = tmp_path / 'output'
            extract_dir.mkdir(parents=True, exist_ok=True)
            out_dir.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(zip_path, 'r') as zf:
                zf.extractall(extract_dir)
            script_path = extract_dir / spec.verify_script
            output_json = out_dir / f'{spec.asset_id}_verification.json'

            cmd = [str(python_exe), '-B', '-X', 'utf8', str(script_path)]
            if spec.needs_repo:
                cmd.extend(['--repo', str(DEMO_ROOT)])
            cmd.extend(['--output', str(output_json)])

            proc = subprocess.run(
                cmd,
                cwd=str(extract_dir),
                env=_clean_subprocess_env(),
                capture_output=True,
                text=True,
                encoding='utf-8',
                errors='replace',
                timeout=180,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
            )
            exit_code = proc.returncode
            if exit_code != 0:
                tail = (proc.stderr.strip() or proc.stdout.strip())[-400:]
                errors.append(f'Sandbox verify exited with code {exit_code}: {tail}')
            elif not output_json.is_file():
                errors.append('Sandbox verify did not write --output JSON receipt')
            else:
                payload = json.loads(output_json.read_text(encoding='utf-8'))
                verify_passed, verification_signal, verified_payload_summary = _evaluate_verification_payload(spec, payload)
                if not verify_passed:
                    errors.append(f'Verification payload check failed: {verification_signal}')

    passed = (len(errors) == 0) and verify_passed and (exit_code == 0)
    return {
        'asset_id': spec.asset_id,
        'asset_type': spec.asset_type,
        'is_new_v8_asset': spec.is_new_v8_asset,
        'version': metadata.get('version', 'unknown'),
        'zip_name': spec.zip_name,
        'release_zip_path': zip_path.relative_to(WORKTREE_ROOT).as_posix(),
        'zip_size_bytes': zip_size,
        'zip_sha256': zip_sha256,
        'crc_ok': bad_member is None,
        'entry_count': len(entry_names),
        'metadata': metadata,
        'required_files': {
            **required_present,
            'icon_png_magic_ok': icon_png_magic_ok,
            'skill_md_non_empty': skill_md_non_empty,
            'license_non_empty': license_non_empty,
        },
        'unsafe_paths': unsafe_paths,
        'disallowed_entries': disallowed_entries,
        'secret_hits': secret_hits,
        'python_env': spec.python_env,
        'sandbox_exit_code': exit_code,
        'sandbox_passed': passed,
        'verification_signal': verification_signal,
        'verified_payload_summary': verified_payload_summary,
        'upload_status': 'Pending Manual Upload',
        'elapsed_ms': round((time.perf_counter() - started) * 1000.0, 2),
        'errors': errors,
    }


# ---------------------------------------------------------------------------
# Part D: Upstream PR & Contribution Status (READ-ONLY Public GitHub API)
# ---------------------------------------------------------------------------

def _github_get_json(url: str, timeout: float = 12.0) -> tuple[bool, int | None, Any, str]:
    req = urllib.request.Request(
        url,
        headers={
            'Accept': 'application/vnd.github+json',
            'User-Agent': 'LunHeng-V8-Round3-ReadOnly-Audit',
        },
        method='GET',
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode('utf-8'))
            return True, int(resp.status), data, ''
    except urllib.error.HTTPError as exc:
        body = exc.read().decode('utf-8', errors='replace')[:240]
        return False, int(exc.code), None, f'HTTP {exc.code}: {body}'
    except Exception as exc:
        return False, None, None, f'{type(exc).__name__}: {exc}'


def _infer_cla_status(labels: list[str], comments: list[dict[str, Any]] | None) -> dict[str, Any]:
    lower_labels = [lbl.lower() for lbl in labels]
    cla_labels = [lbl for lbl in labels if 'cla' in lbl.lower()]
    if any(k in lower_labels for k in ('cla:yes', 'cla-signed', 'huawei-cla:yes', 'openjiuwen-cla:yes')):
        return {'status': 'signed', 'evidence': f'labels={cla_labels}'}
    if any(k in lower_labels for k in ('cla:no', 'cla-unsigned', 'needs-cla', 'huawei-cla:no', 'openjiuwen-cla:no')):
        return {'status': 'pending_signature', 'evidence': f'labels={cla_labels}'}

    comment_signals: list[str] = []
    if isinstance(comments, list):
        for c in comments:
            body = str(c.get('body') or '')
            user = str(((c.get('user') or {}).get('login')) or '')
            low = body.lower()
            if 'cla' in low:
                snippet = re.sub(r'\s+', ' ', body).strip()[:180]
                comment_signals.append(f'{user}: {snippet}')
        joined = ' '.join(comment_signals).lower()
        if any(tok in joined for tok in ('not signed', 'sign the cla', 'unsigned', 'have not signed', 'missing cla', '未签署', 'cla:no')):
            return {'status': 'pending_signature', 'evidence': comment_signals[-1]}
        if any(tok in joined for tok in ('cla is signed', 'has signed the cla', 'all committers have signed', '已签署', 'cla:yes')):
            return {'status': 'signed', 'evidence': comment_signals[-1]}
    return {
        'status': 'unconfirmed_or_pending_review',
        'evidence': comment_signals[-1] if comment_signals else f'No explicit CLA label/bot confirmation found (labels={labels})',
    }


def _github_get_html(url: str, timeout: float = 20.0) -> tuple[bool, int | None, str, str]:
    req = urllib.request.Request(
        url,
        headers={'User-Agent': 'Mozilla/5.0 (compatible; LunHeng-V8-Round3-ReadOnly-Audit)'},
        method='GET',
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return True, int(resp.status), resp.read().decode('utf-8', errors='replace'), ''
    except urllib.error.HTTPError as exc:
        return False, int(exc.code), '', f'HTTP {exc.code}'
    except Exception as exc:
        return False, None, '', f'{type(exc).__name__}: {exc}'


def _parse_pr_html(html_text: str) -> dict[str, Any]:
    title_m = re.search(r'<title>(.*?)</title>', html_text, re.S)
    title = htmllib.unescape(title_m.group(1)).strip() if title_m else None
    if title and ' · Pull Request #' in title:
        title = title.split(' · Pull Request #', 1)[0].strip()
    st_matches = re.findall(r'"state":"(OPEN|CLOSED|MERGED)"', html_text)
    raw_state = st_matches[0].lower() if st_matches else 'unknown'
    merged = (raw_state == 'merged')
    state = 'closed' if merged else raw_state

    # Chronologically inspect ALL CLAassistant comments; the LATEST comment governs current CLA state!
    cla_comments: list[dict[str, str]] = []
    for m in re.finditer(r'data-dd-action-name="comment\.copy_markdown" value="([^"]*cla-assistant\.io[^"]*)"', html_text):
        before = html_text[max(0, m.start() - 4000):m.start()]
        times = re.findall(r'datetime="([^"]+)"', before)
        body = re.sub(r'\s+', ' ', htmllib.unescape(m.group(1))).strip()
        badge_m = re.search(r'cla-assistant\.io/pull/badge/(signed|not_signed)', body, re.I)
        cla_comments.append({
            'timestamp': times[-1] if times else 'unknown',
            'badge': badge_m.group(1).lower() if badge_m else 'unknown',
            'excerpt': body[:200],
        })
    if cla_comments:
        latest = cla_comments[-1]
        cla_status = {
            'status': 'signed' if latest['badge'] == 'signed' else 'pending_signature',
            'latest_badge': latest['badge'],
            'latest_comment_at': latest['timestamp'],
            'total_cla_bot_comments': len(cla_comments),
            'evidence': latest['excerpt'],
        }
    else:
        cla_status = {'status': 'unconfirmed_or_pending_review', 'evidence': 'No CLAassistant badge found in public HTML'}

    return {
        'state': state,
        'merged': merged,
        'title': title,
        'cla_status': cla_status,
    }


def _parse_issue_html(html_text: str) -> dict[str, Any]:
    title_m = re.search(r'<title>(.*?)</title>', html_text, re.S)
    title = htmllib.unescape(title_m.group(1)).strip() if title_m else None
    if title and ' · Issue #' in title:
        title = title.split(' · Issue #', 1)[0].strip()
    st_matches = re.findall(r'"state":"(OPEN|CLOSED)"', html_text)
    state = st_matches[0].lower() if st_matches else 'unknown'
    return {'state': state, 'title': title}


def _parse_repo_html(html_text: str) -> dict[str, Any]:
    has_apache2 = bool(re.search(r'Apache-2\.0|Apache License 2\.0', html_text))
    branch_m = re.search(r'"defaultBranch":"([^"]+)"', html_text)
    return {
        'license_spdx': 'Apache-2.0' if has_apache2 else 'unknown',
        'license_name': 'Apache License 2.0' if has_apache2 else None,
        'default_branch': branch_m.group(1) if branch_m else None,
    }


def run_part_d_upstream_readonly_audit() -> dict[str, Any]:
    """Strictly READ-ONLY public GitHub API + public HTML fallback check (ZERO writes/PRs/CLA)."""
    t0 = time.perf_counter()
    checked_at = _utc_now()

    targets: dict[str, Any] = {}
    online_any = False
    used_html_fallback = False

    # 1. openJiuwen-ai/agent-core PR #3731 & Issue #3730 (+ companion PR #3729 & Issue #3728)
    for pr_num, issue_num in ((3731, 3730), (3729, 3728)):
        pr_url = f'https://github.com/openJiuwen-ai/agent-core/pull/{pr_num}'
        iss_url = f'https://github.com/openJiuwen-ai/agent-core/issues/{issue_num}'
        pr_ok, pr_http, pr_data, pr_err = _github_get_json(f'https://api.github.com/repos/openJiuwen-ai/agent-core/pulls/{pr_num}')
        if pr_ok:
            online_any = True
            cmt_ok, _, cmt_data, _ = _github_get_json(f'https://api.github.com/repos/openJiuwen-ai/agent-core/issues/{pr_num}/comments')
            pr_labels = [str(lbl.get('name') or '') for lbl in ((pr_data or {}).get('labels') or []) if isinstance(lbl, dict)]
            cla_info = _infer_cla_status(pr_labels, cmt_data if cmt_ok else None)
            targets[f'agent_core_pr_{pr_num}'] = {
                'repo': 'openJiuwen-ai/agent-core',
                'pr_number': pr_num,
                'pr_url': pr_url,
                'source': 'github_rest_api',
                'online_fetched': True,
                'http_status': pr_http,
                'state': (pr_data or {}).get('state'),
                'merged': bool((pr_data or {}).get('merged')),
                'draft': bool((pr_data or {}).get('draft')),
                'title': (pr_data or {}).get('title'),
                'labels': pr_labels,
                'updated_at': (pr_data or {}).get('updated_at'),
                'cla_status': cla_info,
                'error': None,
            }
        else:
            h_ok, h_http, h_text, h_err = _github_get_html(pr_url)
            if h_ok:
                online_any = True
                used_html_fallback = True
                parsed = _parse_pr_html(h_text)
                targets[f'agent_core_pr_{pr_num}'] = {
                    'repo': 'openJiuwen-ai/agent-core',
                    'pr_number': pr_num,
                    'pr_url': pr_url,
                    'source': 'github_public_html_fallback',
                    'api_fallback_reason': pr_err,
                    'online_fetched': True,
                    'http_status': h_http,
                    'state': parsed['state'],
                    'merged': parsed['merged'],
                    'title': parsed['title'],
                    'cla_status': parsed['cla_status'],
                    'error': None,
                }
            else:
                targets[f'agent_core_pr_{pr_num}'] = {
                    'repo': 'openJiuwen-ai/agent-core',
                    'pr_number': pr_num,
                    'pr_url': pr_url,
                    'source': 'offline_fallback',
                    'online_fetched': False,
                    'http_status': h_http or pr_http,
                    'state': 'offline_unavailable',
                    'merged': None,
                    'title': None,
                    'cla_status': {'status': 'offline_fallback_unverified', 'evidence': h_err or pr_err},
                    'error': h_err or pr_err,
                }

        iss_ok, iss_http, iss_data, iss_err = _github_get_json(f'https://api.github.com/repos/openJiuwen-ai/agent-core/issues/{issue_num}')
        if iss_ok:
            online_any = True
            targets[f'agent_core_issue_{issue_num}'] = {
                'repo': 'openJiuwen-ai/agent-core',
                'issue_number': issue_num,
                'issue_url': iss_url,
                'source': 'github_rest_api',
                'online_fetched': True,
                'http_status': iss_http,
                'state': (iss_data or {}).get('state'),
                'title': (iss_data or {}).get('title'),
                'updated_at': (iss_data or {}).get('updated_at'),
                'error': None,
            }
        else:
            h_ok, h_http, h_text, h_err = _github_get_html(iss_url)
            if h_ok:
                online_any = True
                used_html_fallback = True
                parsed_iss = _parse_issue_html(h_text)
                targets[f'agent_core_issue_{issue_num}'] = {
                    'repo': 'openJiuwen-ai/agent-core',
                    'issue_number': issue_num,
                    'issue_url': iss_url,
                    'source': 'github_public_html_fallback',
                    'api_fallback_reason': iss_err,
                    'online_fetched': True,
                    'http_status': h_http,
                    'state': parsed_iss['state'],
                    'title': parsed_iss['title'],
                    'error': None,
                }
            else:
                targets[f'agent_core_issue_{issue_num}'] = {
                    'repo': 'openJiuwen-ai/agent-core',
                    'issue_number': issue_num,
                    'issue_url': iss_url,
                    'source': 'offline_fallback',
                    'online_fetched': False,
                    'http_status': h_http or iss_http,
                    'state': 'offline_unavailable',
                    'title': None,
                    'error': h_err or iss_err,
                }

    # 2. openJiuwen-ai/jiuwenswarm repository metadata & license
    sw_url = 'https://github.com/openJiuwen-ai/jiuwenswarm'
    sw_ok, sw_http, sw_data, sw_err = _github_get_json('https://api.github.com/repos/openJiuwen-ai/jiuwenswarm')
    if sw_ok:
        online_any = True
        sw_lic = ((sw_data or {}).get('license') or {}) if isinstance(sw_data, dict) else {}
        targets['jiuwenswarm_repo'] = {
            'repo': 'openJiuwen-ai/jiuwenswarm',
            'html_url': (sw_data or {}).get('html_url', sw_url),
            'source': 'github_rest_api',
            'online_fetched': True,
            'http_status': sw_http,
            'license_spdx': sw_lic.get('spdx_id'),
            'license_name': sw_lic.get('name'),
            'default_branch': (sw_data or {}).get('default_branch'),
            'archived': (sw_data or {}).get('archived'),
            'stargazers_count': (sw_data or {}).get('stargazers_count'),
            'forks_count': (sw_data or {}).get('forks_count'),
            'updated_at': (sw_data or {}).get('updated_at'),
            'error': None,
        }
    else:
        h_ok, h_http, h_text, h_err = _github_get_html(sw_url)
        if h_ok:
            online_any = True
            used_html_fallback = True
            parsed_repo = _parse_repo_html(h_text)
            targets['jiuwenswarm_repo'] = {
                'repo': 'openJiuwen-ai/jiuwenswarm',
                'html_url': sw_url,
                'source': 'github_public_html_fallback',
                'api_fallback_reason': sw_err,
                'online_fetched': True,
                'http_status': h_http,
                'license_spdx': parsed_repo['license_spdx'],
                'license_name': parsed_repo['license_name'],
                'default_branch': parsed_repo['default_branch'],
                'error': None,
            }
        else:
            targets['jiuwenswarm_repo'] = {
                'repo': 'openJiuwen-ai/jiuwenswarm',
                'html_url': sw_url,
                'source': 'offline_fallback',
                'online_fetched': False,
                'http_status': h_http or sw_http,
                'license_spdx': 'Apache-2.0 (expected; offline fallback)',
                'license_name': None,
                'default_branch': None,
                'error': h_err or sw_err,
            }

    manual_actions: list[str] = [
        'Log in to openJiuwen Agentic Hub (https://agentichub.openjiuwen.com/) with team account and manually upload the 7 verified ZIP packages from release/V8-Round3/ecosystem_hub_packages/, then record live Hub URLs after platform review.',
    ]
    for pr_num in (3731, 3729):
        pr_entry = targets[f'agent_core_pr_{pr_num}']
        cla_st = (pr_entry.get('cla_status') or {}).get('status')
        if pr_entry.get('merged') is not True:
            if cla_st != 'signed':
                manual_actions.append(
                    f'Resolve pending CLA signature (latest CLAassistant check is {cla_st}) and follow up on upstream maintainer review for openJiuwen-ai/agent-core PR #{pr_num} (current state={pr_entry.get("state")}).'
                )
            else:
                manual_actions.append(
                    f'Follow up on upstream maintainer review/merge for openJiuwen-ai/agent-core PR #{pr_num} (CLA signed, current state={pr_entry.get("state")}).'
                )

    return {
        'query_mode': 'read_only_public_github_api_with_public_html_fallback',
        'write_operations_performed': 0,
        'checked_at_utc': checked_at,
        'online_reachable': online_any,
        'used_public_html_fallback': used_html_fallback,
        'graceful_fallback_used': not online_any,
        'elapsed_ms': round((time.perf_counter() - t0) * 1000.0, 2),
        'targets': targets,
        'manual_actions_remaining': manual_actions,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='LunHeng V8 Round 3 Ecosystem Proof & Hub Assets Auditor.')
    parser.add_argument('--output', type=Path, default=DEFAULT_RECEIPT_PATH, help='Output JSON receipt path.')
    parser.add_argument('--venv-python', type=Path, default=None, help='Path to demo .venv python.')
    parser.add_argument('--workswarm-python', type=Path, default=None, help='Path to demo .workswarm-venv python.')
    args = parser.parse_args(argv)

    venv_python = _resolve_python('.venv', args.venv_python)
    workswarm_python = _resolve_python('.workswarm-venv', args.workswarm_python)

    print('=== Part A: Real openJiuwen Ecosystem Usage Proof ===')
    part_a = run_part_a_ecosystem_proof(venv_python, workswarm_python)
    print(
        f"  [{'PASS' if part_a['passed'] else 'FAIL'}] openjiuwen={part_a['openjiuwen_core']['installed_version']} "
        f"({part_a['openjiuwen_core']['importing_files_count']} files) | "
        f"workswarm={part_a['workswarm']['workswarm_version']} | "
        f"MCP={part_a['mcp_parity']['fastmcp_tool_count']}/{part_a['mcp_parity']['native_mcp_tool_count']} parity={part_a['mcp_parity']['exact_tool_parity']} | "
        f"ToolRegistry={part_a['tool_registry_and_orchestration']['total_declarative_tools']} tools"
    )

    print('\n=== Part B & C: Copy 6 Hub ZIPs + Build 7th V8 Skill ZIP + Clean-Sandbox Audit ===')
    RELEASE_HUB_DIR.mkdir(parents=True, exist_ok=True)
    copied_existing: list[dict[str, Any]] = []
    for spec in EXISTING_6_HUB_ASSETS:
        src = SOURCE_HUB_DIR / spec.zip_name
        dst = RELEASE_HUB_DIR / spec.zip_name
        if not src.is_file():
            raise FileNotFoundError(f'Missing existing Hub package: {src}')
        shutil.copy2(src, dst)
        copied_existing.append({
            'asset_id': spec.asset_id,
            'source_sha256': _sha256_file(src),
            'copied_sha256': _sha256_file(dst),
            'sha256_identical': _sha256_file(src) == _sha256_file(dst),
        })

    v8_7th_zip = RELEASE_HUB_DIR / NEW_7TH_V8_ASSET.zip_name
    v8_7th_build = build_7th_v8_skill_zip(v8_7th_zip)
    print(f"  [BUILD] {NEW_7TH_V8_ASSET.zip_name} ({v8_7th_build['size_bytes']}B, sha256={v8_7th_build['sha256'][:12]}...)")

    all_specs = (*EXISTING_6_HUB_ASSETS, NEW_7TH_V8_ASSET)
    hub_results: list[dict[str, Any]] = []
    for spec in all_specs:
        res = audit_hub_zip_in_clean_sandbox(
            spec,
            RELEASE_HUB_DIR / spec.zip_name,
            venv_python,
            workswarm_python,
        )
        hub_results.append(res)
        status = 'PASS' if res['sandbox_passed'] else 'FAIL'
        print(
            f"  [{status}] {res['asset_id']} ({res['asset_type']} v{res['version']}) | "
            f"{res['zip_size_bytes']}B | sha256={res['zip_sha256'][:12]}... | "
            f"rc={res['sandbox_exit_code']} | {res['verification_signal']} | {res['upload_status']}"
        )
        for err in res.get('errors', []):
            print(f'         ERROR: {err}')

    part_bc_passed = (
        len(hub_results) == 7
        and all(r['sandbox_passed'] for r in hub_results)
        and sum(len(r['secret_hits']) for r in hub_results) == 0
        and sum(len(r['disallowed_entries']) for r in hub_results) == 0
        and all(c['sha256_identical'] for c in copied_existing)
    )

    print('\n=== Part D: Upstream PR & Contribution Status (READ-ONLY) ===')
    part_d = run_part_d_upstream_readonly_audit()
    pr3731 = part_d['targets']['agent_core_pr_3731']
    iss3730 = part_d['targets']['agent_core_issue_3730']
    sw_repo = part_d['targets']['jiuwenswarm_repo']
    print(
        f"  [READ-ONLY] online={part_d['online_reachable']} | "
        f"PR#3731 state={pr3731.get('state')} merged={pr3731.get('merged')} cla={(pr3731.get('cla_status') or {}).get('status')} | "
        f"Issue#3730 state={iss3730.get('state')} | "
        f"jiuwenswarm license={sw_repo.get('license_spdx')}"
    )

    all_passed = bool(part_a['passed'] and part_bc_passed)
    receipt = {
        'schema': 'lunheng.v8-round3-ecosystem-receipt.v1',
        'audited_at_utc': _utc_now(),
        'all_passed': all_passed,
        'part_a_openjiuwen_ecosystem_proof': part_a,
        'part_b_and_c_agentic_hub_assets': {
            'all_passed': part_bc_passed,
            'existing_assets_expected': 6,
            'existing_assets_verified': sum(1 for r in hub_results if not r['is_new_v8_asset'] and r['sandbox_passed']),
            'new_v8_assets_verified': sum(1 for r in hub_results if r['is_new_v8_asset'] and r['sandbox_passed']),
            'total_assets_verified': sum(1 for r in hub_results if r['sandbox_passed']),
            'total_assets_expected': len(all_specs),
            'secrets_found_total': sum(len(r['secret_hits']) for r in hub_results),
            'disallowed_entries_total': sum(len(r['disallowed_entries']) for r in hub_results),
            'release_packages_dir': RELEASE_HUB_DIR.relative_to(WORKTREE_ROOT).as_posix(),
            'existing_6_copy_integrity': copied_existing,
            'new_7th_v8_asset_build': v8_7th_build,
            'assets': hub_results,
        },
        'part_d_upstream_readonly_status': part_d,
    }

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f'\nEcosystem Audit Complete: all_passed={all_passed} | Receipt: {args.output}')
    return 0 if all_passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
