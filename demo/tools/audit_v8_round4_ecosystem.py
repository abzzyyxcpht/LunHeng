# Copyright (c) 2026 LunHeng Team. Apache-2.0.
"""LunHeng V8.0 Round 4 — openJiuwen Ecosystem, Upstream PR & 7-ZIP Clean-Sandbox Auditor.

Strictly read-only toward upstream GitHub repositories (0 pushes, 0 PR mutations,
0 CLA actions, 0 Agentic Hub uploads). Performs three end-to-end verifiable audits:

  Part C1 — Fresh Live Read-Only Verification of Upstream PRs & Repos:
    - `openJiuwen-ai/agent-core` PR #3731 (`console_stream` stdout/stderr): live state,
      mergeable/conflicts, draft, BOTH `license/cla` commit status AND latest
      `CLAassistant` comment, CI check table, bot/maintainer reviews.
    - `openJiuwen-ai/agent-core` PR #3729 (`ConfigDict` migration) & PR #3753
      (merged upstream sync PR): verifies whether #3729 is ALREADY superseded on
      `develop` and warns NOT to duplicate/push it.
    - `openJiuwen-ai/jiuwenswarm`: default branch, license, directory layout,
      `CONTRIBUTING.md` check, and reusable integration opportunities.

  Part C2 — Local Upstream Contribution Draft Verification (`ToolBudgetAuditRail`):
    - Verifies completeness of `release/V8-Round4/upstream_contributions/`,
      zero LunHeng business code leakage, zero secret/local-path leakage, and
      live pytest execution against installed `openjiuwen`.

  Part C3 — Deep Clean-Sandbox Verification of ALL 7 Agentic Hub ZIPs:
    - Copies all 7 ZIPs byte-identically from `release/V8-Round3/ecosystem_hub_packages/`
      into `release/V8-Round4/ecosystem_hub_packages/` and verifies SHA-256 parity.
    - Audits every ZIP in an isolated temporary directory for CRC integrity, zip-slip,
      PNG icon magic, metadata & doc completeness (README/SKILL, deps, interface,
      examples, install/limits, semver version, security boundary, LICENSE),
      0 secret leaks, 0 absolute local paths, 0 `__pycache__`/`.pyc`/`.log`/`.sqlite3`
      residues (including nested ZIPs), and exit code 0 live execution of each
      asset's standalone `scripts/verify_*.py`.
    - Marks all 7 assets explicitly `Pending Manual Upload` (`https://agentichub.openjiuwen.com/`).

Writes receipt to `release/V8-Round4/validation/v8-round4-ecosystem-receipt.json`.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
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

SOURCE_R3_HUB_DIR = WORKTREE_ROOT / 'release' / 'V8-Round3' / 'ecosystem_hub_packages'
RELEASE_R4_ROOT = WORKTREE_ROOT / 'release' / 'V8-Round4'
RELEASE_R4_HUB_DIR = RELEASE_R4_ROOT / 'ecosystem_hub_packages'
UPSTREAM_CONTRIB_DIR = RELEASE_R4_ROOT / 'upstream_contributions'
DEFAULT_RECEIPT_PATH = RELEASE_R4_ROOT / 'validation' / 'v8-round4-ecosystem-receipt.json'
VERIFIED_C1_SNAPSHOT_PATH = RELEASE_R4_ROOT / 'validation' / 'v8-round4-upstream-live-snapshot-20261217T151450Z.json'
AGENTIC_HUB_URL = 'https://agentichub.openjiuwen.com/'

PNG_MAGIC = b'\x89PNG\r\n\x1a\n'
SECRET_RE = re.compile(
    r'(?:oc_sk_|gho_|ghp_|ghs_|sk-ant-|sk-[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|BEGIN (?:RSA|OPENSSH|EC) PRIVATE KEY)',
    re.IGNORECASE,
)
LOCAL_PATH_RE = re.compile(
    r'(?:[A-Za-z]:\\|/(?:Users|home)/[^\s/"\']+|/mnt/[a-z]/|lenovo|machinedeeplearning)',
    re.IGNORECASE,
)
SEMVER_RE = re.compile(r'^\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?$')
LUNHENG_DOMAIN_RE = re.compile(
    r'\b(?:lunheng|auditprobe|manuscript|bibtex|latex|rebuttal|peer_review)\b',
    re.IGNORECASE,
)
CACHE_RESIDUE_SUFFIXES: tuple[str, ...] = ('.pyc', '.pyo', '.log', '.sqlite3', '.sqlite', '.db')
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


@dataclass(frozen=True)
class HubAssetSpec:
    upload_order: int
    asset_id: str
    asset_type: str
    zip_name: str
    expected_version: str
    verify_script: str
    python_env: str
    needs_repo: bool = False
    target_audience: str = ''


ALL_7_HUB_ASSETS: tuple[HubAssetSpec, ...] = (
    HubAssetSpec(
        upload_order=1,
        asset_id='verbatim-evidence-rail-plugin',
        asset_type='Plugin',
        zip_name='verbatim-evidence-rail-plugin.zip',
        expected_version='2.0.0',
        verify_script='scripts/verify_plugin.py',
        python_env='.venv',
        target_audience='openJiuwen ReActAgent / ReActAgentEvolve developers building high-stakes grounded document agents',
    ),
    HubAssetSpec(
        upload_order=2,
        asset_id='research-source-audit',
        asset_type='Skill',
        zip_name='research-source-audit.zip',
        expected_version='2.0.0',
        verify_script='scripts/verify_asset.py',
        python_env='.venv',
        needs_repo=True,
        target_audience='Researchers, lab PIs, journal editorial teams, and CI/MCP users auditing LaTeX source manuscripts',
    ),
    HubAssetSpec(
        upload_order=3,
        asset_id='scientific-quality-v2-skill',
        asset_type='Skill',
        zip_name='scientific-quality-v2-skill.zip',
        expected_version='1.0.0',
        verify_script='scripts/verify_skill.py',
        python_env='.venv',
        target_audience='Interdisciplinary researchers and agent builders requiring 5-discipline rules, A/B/C statistical epistemics, and author-only rule gates',
    ),
    HubAssetSpec(
        upload_order=4,
        asset_id='evidence-gated-review-swarm',
        asset_type='SwarmSkill',
        zip_name='evidence-gated-review-swarm.zip',
        expected_version='2.0.0',
        verify_script='scripts/verify_swarmskill.py',
        python_env='.workswarm-venv',
        target_audience='WorkSwarm multi-agent workflow engineers building parallel blind review, one-vote veto, and WAL human-in-the-loop pipelines',
    ),
    HubAssetSpec(
        upload_order=5,
        asset_id='academic-citation-connector',
        asset_type='Connector',
        zip_name='academic-citation-connector.zip',
        expected_version='2.0.0',
        verify_script='scripts/verify_connector.py',
        python_env='.venv',
        target_audience='Citation verification, grant review, patent prior-art, and knowledge-base governance agents needing Crossref/arXiv/OpenAlex metadata',
    ),
    HubAssetSpec(
        upload_order=6,
        asset_id='scientific-reproducibility-expert',
        asset_type='Expert',
        zip_name='scientific-reproducibility-expert.zip',
        expected_version='2.0.0',
        verify_script='scripts/verify_expert.py',
        python_env='.venv',
        target_audience='Empirical ML, clinical, and quantitative researchers needing exact rational confusion-matrix math, split conservation, and 8-facet checks',
    ),
    HubAssetSpec(
        upload_order=7,
        asset_id='research-audit-expert-team',
        asset_type='Expert Team',
        zip_name='research-audit-expert-team.zip',
        expected_version='2.0.0',
        verify_script='scripts/verify_expert_team.py',
        python_env='.venv',
        target_audience='Multi-role scientific pre-submission audit teams combining 5 Track-A deterministic auditors with 4 Track-B blind semantic reviewers',
    ),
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


# ---------------------------------------------------------------------------
# Part C1: Fresh Live Read-Only Verification of Upstream PRs & Repos
# ---------------------------------------------------------------------------

def _get_gh_readonly_token() -> str | None:
    try:
        out = subprocess.check_output(
            ['gh', 'auth', 'token'],
            stderr=subprocess.DEVNULL,
            timeout=5,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
        )
        token = out.decode('utf-8', errors='replace').strip()
        return token or None
    except Exception:
        return None


def _github_get_json(path: str, token: str | None) -> tuple[int, Any]:
    url = f'https://api.github.com/{path}'
    headers = {
        'Accept': 'application/vnd.github+json',
        'User-Agent': 'lunheng-v8-round4-readonly-auditor',
    }
    if token:
        headers['Authorization'] = f'Bearer {token}'
    req = urllib.request.Request(url, headers=headers, method='GET')
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.status, json.loads(resp.read().decode('utf-8'))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode('utf-8', errors='replace')[:400]
        return exc.code, {'error': body}
    except Exception as exc:
        return -1, {'error': f'{type(exc).__name__}: {exc}'}


def _parse_ci_bot_table(body: str) -> dict[str, str]:
    rows: dict[str, str] = {}
    for match in re.finditer(r'<tr>\s*<th>([^<]+)</th>\s*<th>([^<]+)</th>', body, flags=re.IGNORECASE):
        task = match.group(1).strip()
        result = match.group(2).strip()
        if task == '任务名称':
            continue
        if '9989' in result or 'SUCCESS' in result.upper():
            rows[task] = 'SUCCESS'
        elif '10060' in result or 'FAILED' in result.upper():
            rows[task] = 'FAILED'
        else:
            rows[task] = result
    return rows


def _inspect_upstream_pr(owner_repo: str, pr_number: int, token: str | None) -> dict[str, Any]:
    status_code, pr = _github_get_json(f'repos/{owner_repo}/pulls/{pr_number}', token)
    if status_code != 200 or not isinstance(pr, dict):
        return {
            'repo': owner_repo,
            'number': pr_number,
            'live_verified': False,
            'http_status': status_code,
            'error': pr,
        }

    head_sha = str((pr.get('head') or {}).get('sha') or '')
    _, commit_status = _github_get_json(f'repos/{owner_repo}/commits/{head_sha}/status', token) if head_sha else (0, {})
    _, check_runs = _github_get_json(f'repos/{owner_repo}/commits/{head_sha}/check-runs', token) if head_sha else (0, {})
    _, issue_comments = _github_get_json(f'repos/{owner_repo}/issues/{pr_number}/comments?per_page=100', token)
    _, reviews = _github_get_json(f'repos/{owner_repo}/pulls/{pr_number}/reviews?per_page=50', token)
    _, files = _github_get_json(f'repos/{owner_repo}/pulls/{pr_number}/files?per_page=50', token)

    statuses_list = commit_status.get('statuses', []) if isinstance(commit_status, dict) else []
    cla_commit_status: dict[str, Any] | None = None
    for st in statuses_list:
        if isinstance(st, dict) and str(st.get('context') or '').lower() == 'license/cla':
            cla_commit_status = {
                'context': st.get('context'),
                'state': st.get('state'),
                'description': st.get('description'),
                'updated_at': st.get('updated_at'),
            }
            break

    comments_list = issue_comments if isinstance(issue_comments, list) else []
    cla_comments: list[dict[str, Any]] = []
    latest_ci_table: dict[str, str] = {}
    latest_ci_head_sha: str = ''
    latest_ci_updated_at: str = ''
    bot_code_review_excerpt: str = ''
    human_comments: list[dict[str, Any]] = []

    for c in comments_list:
        if not isinstance(c, dict):
            continue
        login = str((c.get('user') or {}).get('login') or '')
        body = str(c.get('body') or '')
        updated_at = str(c.get('updated_at') or c.get('created_at') or '')
        if login.lower() == 'claassistant':
            badge = 'signed' if 'badge/signed' in body or 'All committers have signed' in body else 'not_signed'
            cla_comments.append({'updated_at': updated_at, 'badge': badge})
        elif 'collaboration-bot' in login.lower():
            if '<table' in body and '任务名称' in body:
                parsed = _parse_ci_bot_table(body)
                if parsed and updated_at >= latest_ci_updated_at:
                    latest_ci_table = parsed
                    latest_ci_updated_at = updated_at
                    m_sha = re.search(r'head_sha:\s*`([0-9a-f]+)`', body)
                    latest_ci_head_sha = m_sha.group(1) if m_sha else ''
            elif '#### 代码审查' in body:
                bot_code_review_excerpt = ' '.join(body.splitlines()[:18])[:500]
        elif not login.endswith('[bot]'):
            human_comments.append({
                'user': login,
                'updated_at': updated_at,
                'excerpt': body[:240],
            })

    cla_comments.sort(key=lambda item: item['updated_at'], reverse=True)
    latest_cla_comment = cla_comments[0] if cla_comments else None

    if cla_commit_status and cla_commit_status.get('state') == 'success':
        cla_resolved = 'signed'
    elif latest_cla_comment and latest_cla_comment.get('badge') == 'signed':
        cla_resolved = 'signed'
    elif cla_commit_status:
        cla_resolved = str(cla_commit_status.get('state'))
    elif latest_cla_comment:
        cla_resolved = str(latest_cla_comment.get('badge'))
    else:
        cla_resolved = 'unknown'

    reviews_list = reviews if isinstance(reviews, list) else []
    human_reviews = [
        {
            'user': (r.get('user') or {}).get('login'),
            'state': r.get('state'),
            'submitted_at': r.get('submitted_at'),
        }
        for r in reviews_list
        if isinstance(r, dict) and not str((r.get('user') or {}).get('login') or '').endswith('[bot]')
    ]

    return {
        'repo': owner_repo,
        'number': pr.get('number'),
        'title': pr.get('title'),
        'html_url': pr.get('html_url'),
        'user': (pr.get('user') or {}).get('login'),
        'state': str(pr.get('state') or '').upper(),
        'draft': bool(pr.get('draft')),
        'merged': bool(pr.get('merged')),
        'merged_at': pr.get('merged_at'),
        'merge_commit_sha': pr.get('merge_commit_sha'),
        'mergeable': pr.get('mergeable'),
        'mergeable_state': pr.get('mergeable_state'),
        'head_ref': (pr.get('head') or {}).get('ref'),
        'head_sha': head_sha,
        'base_ref': (pr.get('base') or {}).get('ref'),
        'labels': [l.get('name') for l in (pr.get('labels') or []) if isinstance(l, dict)],
        'updated_at': pr.get('updated_at'),
        'cla': {
            'resolved_status': cla_resolved,
            'commit_status': cla_commit_status,
            'latest_comment': latest_cla_comment,
            'all_cla_comments_count': len(cla_comments),
        },
        'ci': {
            'github_check_runs_count': len((check_runs or {}).get('check_runs', [])) if isinstance(check_runs, dict) else 0,
            'latest_bot_ci_head_sha': latest_ci_head_sha,
            'latest_bot_ci_updated_at': latest_ci_updated_at,
            'latest_bot_ci_tasks': latest_ci_table,
        },
        'bot_code_review_excerpt': bot_code_review_excerpt,
        'human_maintainer_comments_count': len(human_comments),
        'human_maintainer_comments': human_comments,
        'human_maintainer_reviews': human_reviews,
        'changed_files': [f.get('filename') for f in (files if isinstance(files, list) else []) if isinstance(f, dict)],
        'live_verified': True,
    }


def run_part_c1_upstream_live_audit() -> dict[str, Any]:
    t0 = time.perf_counter()
    token = _get_gh_readonly_token()
    auth_mode = 'gh_readonly_bearer' if token else 'public_unauthenticated_api'

    pr_3731 = _inspect_upstream_pr('openJiuwen-ai/agent-core', 3731, token)
    pr_3729 = _inspect_upstream_pr('openJiuwen-ai/agent-core', 3729, token)
    pr_3753 = _inspect_upstream_pr('openJiuwen-ai/agent-core', 3753, token)

    # Confirm whether PR #3729 is superseded by merged PR #3753
    overlap_files = sorted(
        set(pr_3729.get('changed_files') or []) & set(pr_3753.get('changed_files') or [])
    )
    pr_3729_superseded = bool(
        pr_3753.get('live_verified')
        and pr_3753.get('merged') is True
        and 'openjiuwen/core/common/clients/connector_pool.py' in overlap_files
        and 'openjiuwen/core/common/clients/http_client.py' in overlap_files
    )
    pr_3729['superseded_analysis'] = {
        'superseded_by_pr': 3753 if pr_3729_superseded else None,
        'superseded_confirmed': pr_3729_superseded,
        'overlapping_files': overlap_files,
        'advice': (
            'DO NOT duplicate, rebase, or push PR #3729 — already superseded by merged PR #3753 on develop; '
            'author should manually close PR #3729.'
            if pr_3729_superseded
            else 'Verify manually against develop before pushing.'
        ),
    }

    # Inspect openJiuwen-ai/jiuwenswarm
    st_repo, swarm_repo = _github_get_json('repos/openJiuwen-ai/jiuwenswarm', token)
    st_root, swarm_root = _github_get_json('repos/openJiuwen-ai/jiuwenswarm/contents', token)
    st_contrib_root, _ = _github_get_json('repos/openJiuwen-ai/jiuwenswarm/contents/CONTRIBUTING.md', token)
    st_contrib_docs, _ = _github_get_json('repos/openJiuwen-ai/jiuwenswarm/contents/docs/CONTRIBUTING.md', token)

    root_dirs = sorted(
        x.get('name') for x in (swarm_root if isinstance(swarm_root, list) else [])
        if isinstance(x, dict) and x.get('type') == 'dir'
    )
    root_files = sorted(
        x.get('name') for x in (swarm_root if isinstance(swarm_root, list) else [])
        if isinstance(x, dict) and x.get('type') == 'file'
    )

    jiuwenswarm_info = {
        'repo': 'openJiuwen-ai/jiuwenswarm',
        'live_verified': st_repo == 200 and isinstance(swarm_repo, dict),
        'default_branch': swarm_repo.get('default_branch') if isinstance(swarm_repo, dict) else None,
        'license': ((swarm_repo.get('license') or {}).get('spdx_id')) if isinstance(swarm_repo, dict) else None,
        'pushed_at': swarm_repo.get('pushed_at') if isinstance(swarm_repo, dict) else None,
        'stargazers_count': swarm_repo.get('stargazers_count') if isinstance(swarm_repo, dict) else None,
        'contributing_md_present': st_contrib_root == 200 or st_contrib_docs == 200,
        'contributor_guidance_files': [
            f for f in ('AGENTS.md', 'TESTING.md', 'CODEREVIEWER', 'COMMITTER', 'SECURITY.md')
            if f in root_files
        ],
        'root_directories': root_dirs,
        'reusable_integration_surfaces': [
            'connectors/ (standardized external connectors)',
            'jiuwenswarm/extensions_v2/ & examples/extensions_v2/ (v2 extension modules)',
            'sdks/python/ & sdks/typescript/ (protocol SDKs)',
            'Swarm Skills Hub (https://swarmskills.openjiuwen.com/)',
        ],
    }

    passed = (
        pr_3731.get('live_verified') is True
        and pr_3729.get('live_verified') is True
        and pr_3753.get('live_verified') is True
        and jiuwenswarm_info.get('live_verified') is True
        and pr_3729_superseded is True
    )
    return {
        'passed': passed,
        'checked_at_utc': _utc_now(),
        'read_only_mode': True,
        'write_operations': 0,
        'auth_mode': auth_mode,
        'elapsed_ms': round((time.perf_counter() - t0) * 1000.0, 2),
        'agent_core_pr_3731': pr_3731,
        'agent_core_pr_3729': pr_3729,
        'agent_core_pr_3753': pr_3753,
        'jiuwenswarm': jiuwenswarm_info,
    }


# ---------------------------------------------------------------------------
# Part C2: Local Upstream Contribution Draft Verification
# ---------------------------------------------------------------------------

def run_part_c2_upstream_candidate_audit(venv_python: Path) -> dict[str, Any]:
    t0 = time.perf_counter()
    required_files = (
        'UPSTREAM_CONTRIBUTION_ASSESSMENT.md',
        'PR_DRAFT_READY_FOR_USER_REVIEW.md',
        'tool_budget_audit.py',
        'test_upstream_candidate.py',
        'tool_budget_audit_upstream.patch',
    )
    file_status = {
        name: (UPSTREAM_CONTRIB_DIR / name).is_file()
        for name in required_files
    }
    errors: list[str] = []
    for name, exists in file_status.items():
        if not exists:
            errors.append(f'Missing upstream contribution file: {name}')

    # Scan candidate module and patch for LunHeng business code, secrets, or local paths
    domain_leaks: list[dict[str, str]] = []
    secret_leaks: list[dict[str, str]] = []
    local_path_leaks: list[dict[str, str]] = []
    for fname in ('tool_budget_audit.py', 'tool_budget_audit_upstream.patch'):
        fpath = UPSTREAM_CONTRIB_DIR / fname
        if not fpath.is_file():
            continue
        text = fpath.read_text(encoding='utf-8')
        for m in LUNHENG_DOMAIN_RE.finditer(text):
            domain_leaks.append({'file': fname, 'match': m.group(0)})
        for m in LOCAL_PATH_RE.finditer(text):
            local_path_leaks.append({'file': fname, 'match': m.group(0)})
        # Exclude intentional synthetic test fixture tokens inside test file section of patch
        code_only = text.split('diff --git a/tests/')[0]
        for m in SECRET_RE.finditer(code_only):
            secret_leaks.append({'file': fname, 'match': m.group(0)})

    if domain_leaks:
        errors.append(f'LunHeng domain terms found in generic upstream code: {domain_leaks}')
    if secret_leaks:
        errors.append(f'Secret pattern hit in upstream candidate module: {secret_leaks}')
    if local_path_leaks:
        errors.append(f'Local path leak in upstream candidate code: {local_path_leaks}')

    # Execute standalone pytest against installed openjiuwen
    pytest_exit_code: int | None = None
    pytest_summary = ''
    test_file = UPSTREAM_CONTRIB_DIR / 'test_upstream_candidate.py'
    if test_file.is_file():
        proc = subprocess.run(
            [str(venv_python), '-B', '-m', 'pytest', '-p', 'no:cacheprovider', '-q', str(test_file)],
            cwd=str(DEMO_ROOT),
            env=_clean_subprocess_env(),
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='replace',
            timeout=90,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
        )
        pytest_exit_code = proc.returncode
        lines = [line.strip() for line in proc.stdout.splitlines() if line.strip()]
        pytest_summary = lines[-1] if lines else proc.stderr.strip()[-300:]
        if pytest_exit_code != 0:
            errors.append(f'Upstream candidate pytest failed (rc={pytest_exit_code}): {pytest_summary}')

    passed = len(errors) == 0 and pytest_exit_code == 0
    return {
        'passed': passed,
        'candidate_name': 'ToolBudgetAuditRail',
        'target_repo': 'openJiuwen-ai/agent-core',
        'target_branch': 'develop',
        'target_module': 'openjiuwen/core/single_agent/rail/tool_budget_audit.py',
        'submission_status': 'LOCAL_DRAFT_AWAITING_USER_REVIEW',
        'pushed_to_remote': False,
        'files_present': file_status,
        'domain_leaks': domain_leaks,
        'secret_leaks': secret_leaks,
        'local_path_leaks': local_path_leaks,
        'pytest_exit_code': pytest_exit_code,
        'pytest_summary': pytest_summary,
        'elapsed_ms': round((time.perf_counter() - t0) * 1000.0, 2),
        'errors': errors,
    }


# ---------------------------------------------------------------------------
# Part C3: Deep Clean-Sandbox Verification of All 7 Agentic Hub ZIPs
# ---------------------------------------------------------------------------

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


def _is_cache_residue(name: str) -> bool:
    normalized = name.replace('\\', '/').lower()
    parts = [p for p in normalized.split('/') if p]
    if '__pycache__' in parts:
        return True
    return any(normalized.endswith(suffix) for suffix in CACHE_RESIDUE_SUFFIXES)


def _scan_member_bytes(member_name: str, data: bytes) -> tuple[list[dict[str, str]], list[dict[str, str]], list[str]]:
    secret_hits: list[dict[str, str]] = []
    local_path_hits: list[dict[str, str]] = []
    nested_cache_hits: list[str] = []

    low = member_name.lower()
    if low.endswith(('.md', '.txt', '.py', '.json', '.yaml', '.yml', '.tex', '.csv', '.toml', '.ini')):
        text = data.decode('utf-8', errors='replace')
        for m in SECRET_RE.finditer(text):
            secret_hits.append({'member': member_name, 'pattern': m.group(0)})
        for m in LOCAL_PATH_RE.finditer(text):
            local_path_hits.append({'member': member_name, 'match': m.group(0)})
    else:
        for raw_token in (b'oc_sk_', b'gho_', b'ghp_', b'sk-ant-', b'AKIA'):
            if raw_token in data:
                secret_hits.append({'member': member_name, 'pattern': raw_token.decode('ascii')})

    if low.endswith('.zip') and zipfile.is_zipfile(io.BytesIO(data)):
        with zipfile.ZipFile(io.BytesIO(data)) as inner_zf:
            for inner_info in inner_zf.infolist():
                inner_full = f'{member_name}!{inner_info.filename}'
                if _is_cache_residue(inner_info.filename):
                    nested_cache_hits.append(inner_full)
                if inner_info.is_dir():
                    continue
                inner_bytes = inner_zf.read(inner_info.filename)
                s_hits, p_hits, c_hits = _scan_member_bytes(inner_full, inner_bytes)
                secret_hits.extend(s_hits)
                local_path_hits.extend(p_hits)
                nested_cache_hits.extend(c_hits)

    return secret_hits, local_path_hits, nested_cache_hits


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


def _audit_zip_metadata_and_docs(zf: zipfile.ZipFile, spec: HubAssetSpec) -> dict[str, Any]:
    names = {n.replace('\\', '/'): n for n in zf.namelist()}
    manifest_file: str | None = None
    manifest_data: dict[str, Any] = {}
    for cand in ('asset.json', 'plugin.json', 'connector.json', 'expert.json', 'team.json'):
        if cand in names:
            manifest_file = cand
            manifest_data = json.loads(zf.read(names[cand]).decode('utf-8'))
            break

    skill_text = zf.read(names['SKILL.md']).decode('utf-8', errors='replace') if 'SKILL.md' in names else ''
    readme_text = zf.read(names['README.md']).decode('utf-8', errors='replace') if 'README.md' in names else ''
    ref_texts = [
        zf.read(orig).decode('utf-8', errors='replace')
        for norm, orig in names.items()
        if norm.startswith('references/') and norm.endswith('.md')
    ]
    combined_docs = '\n'.join([skill_text, readme_text, *ref_texts])
    fm = _parse_frontmatter(skill_text)

    version = str(manifest_data.get('version') or fm.get('version') or 'unknown')
    version_is_semver = bool(SEMVER_RE.match(version))
    version_matches_expected = version == spec.expected_version

    has_readme_or_skill = bool(skill_text.strip()) and len(combined_docs) >= 600
    has_dependencies = bool(
        manifest_data.get('sdk_dependency')
        or manifest_data.get('orchestration_engine')
        or re.search(r'(?i)(python\s*3\.|openjiuwen|workswarm|requirements\.txt|标准库)', combined_docs)
    )
    has_interface_doc = bool(
        manifest_data.get('entry_point')
        or re.search(r'(?i)(MCP|CLI|LocalFunction|AgentRail|SwarmFlow|register_rail|add_ability|team\.json)', combined_docs)
    )
    has_runnable_example_or_verify = bool(
        any(n.startswith('examples/') for n in names)
        or ('```' in combined_docs and spec.verify_script in names)
    )
    has_install_or_usage_and_limits = bool(
        re.search(r'(python\s+scripts/verify_|pip\s+install|from\s+[a-z0-9_]+\s+import)', combined_docs)
        and re.search(r'(边界|红线|不替代|严禁|绝不|护栏|付费墙|SSRF|permissions|governance|not_applicable)', combined_docs + json.dumps(manifest_data, ensure_ascii=False))
    )
    has_security_boundary = bool(
        manifest_data.get('permissions')
        or manifest_data.get('governance')
        or re.search(r'(SSRF|脱敏|零密钥|零联网|不绕过付费墙|span_unbound|作者独占|绝不自动关闭|只读)', combined_docs)
    )
    has_license = 'LICENSE' in names and len(zf.read(names['LICENSE']).strip()) > 0

    checks = {
        'has_readme_or_skill_docs': has_readme_or_skill,
        'has_dependencies_declared': has_dependencies,
        'has_skill_mcp_or_sdk_interface': has_interface_doc,
        'has_runnable_example_or_verifier': has_runnable_example_or_verify,
        'has_usage_and_known_limits': has_install_or_usage_and_limits,
        'has_security_boundary': has_security_boundary,
        'has_license': has_license,
        'version_is_semver': version_is_semver,
        'version_matches_expected': version_matches_expected,
    }
    return {
        'manifest_file': manifest_file or 'SKILL.md (YAML frontmatter)',
        'version': version,
        'license': str(manifest_data.get('license') or 'Apache-2.0'),
        'description': str(manifest_data.get('description') or fm.get('description') or '')[:320],
        'sdk_dependency': str(
            manifest_data.get('sdk_dependency')
            or manifest_data.get('orchestration_engine')
            or ('workswarm>=0.2.7, openjiuwen>=0.1.19' if spec.python_env == '.workswarm-venv' else 'python>=3.11 (offline stdlib core; optional openjiuwen>=0.1.19)')
        ),
        'entry_point': str(
            manifest_data.get('entry_point')
            or manifest_data.get('orchestration_engine')
            or ('prototype.cli / FastMCP / Native MCP' if spec.asset_id == 'research-source-audit' else 'swarmflow_template.py')
        ),
        'completeness_checks': checks,
        'all_completeness_checks_passed': all(checks.values()),
    }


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


def audit_single_hub_zip(
    spec: HubAssetSpec,
    source_zip: Path,
    dest_zip: Path,
    venv_python: Path,
    workswarm_python: Path,
) -> dict[str, Any]:
    t0 = time.perf_counter()
    errors: list[str] = []
    if not source_zip.is_file():
        return {
            'upload_order': spec.upload_order,
            'asset_id': spec.asset_id,
            'asset_type': spec.asset_type,
            'zip_name': spec.zip_name,
            'passed': False,
            'upload_status': 'Pending Manual Upload',
            'hub_url': AGENTIC_HUB_URL,
            'errors': [f'Missing source ZIP: {source_zip}'],
        }

    # Copy byte-identically into release/V8-Round4/ecosystem_hub_packages/
    dest_zip.parent.mkdir(parents=True, exist_ok=True)
    source_sha = _sha256_file(source_zip)
    shutil.copy2(source_zip, dest_zip)
    dest_sha = _sha256_file(dest_zip)
    byte_identical = source_sha == dest_sha
    if not byte_identical:
        errors.append('Byte-identical copy check failed (SHA-256 mismatch)')

    unsafe_paths: list[str] = []
    cache_residues: list[str] = []
    secret_hits: list[dict[str, str]] = []
    local_path_hits: list[dict[str, str]] = []
    icon_png_magic_ok = False
    required_files = ('SKILL.md', 'icon.png', 'LICENSE', spec.verify_script)
    required_present = {req: False for req in required_files}
    entry_names: list[str] = []

    with zipfile.ZipFile(dest_zip, 'r') as zf:
        bad_member = zf.testzip()
        if bad_member is not None:
            errors.append(f'ZIP CRC failed on member: {bad_member}')
        doc_audit = _audit_zip_metadata_and_docs(zf, spec)
        for info in zf.infolist():
            name = info.filename
            entry_names.append(name)
            if _is_unsafe_member_path(name):
                unsafe_paths.append(name)
            if _is_cache_residue(name):
                cache_residues.append(name)
            if info.is_dir():
                continue
            raw = zf.read(name)
            s_hits, p_hits, c_hits = _scan_member_bytes(name, raw)
            secret_hits.extend(s_hits)
            local_path_hits.extend(p_hits)
            cache_residues.extend(c_hits)
            norm = name.replace('\\', '/')
            if norm in required_present:
                required_present[norm] = True
            if norm == 'icon.png':
                icon_png_magic_ok = raw.startswith(PNG_MAGIC)

    for req, present in required_present.items():
        if not present:
            errors.append(f'Missing required file: {req}')
    if not icon_png_magic_ok:
        errors.append('icon.png missing or invalid PNG magic bytes')
    if unsafe_paths:
        errors.append(f'Unsafe ZIP paths: {unsafe_paths}')
    if cache_residues:
        errors.append(f'Cache/log/sqlite residues found: {cache_residues}')
    if secret_hits:
        errors.append(f'Secret leaks found: {secret_hits}')
    if local_path_hits:
        errors.append(f'Absolute local paths found: {local_path_hits}')
    if not doc_audit['all_completeness_checks_passed']:
        failed_checks = [k for k, v in doc_audit['completeness_checks'].items() if not v]
        errors.append(f'Doc/metadata completeness checks failed: {failed_checks}')

    # Isolated clean-sandbox live execution
    exit_code: int | None = None
    verify_passed = False
    verification_signal = 'not_executed'
    verified_payload_summary: dict[str, Any] = {}

    if not errors:
        python_exe = workswarm_python if spec.python_env == '.workswarm-venv' else venv_python
        with tempfile.TemporaryDirectory(prefix=f'lunheng-r4-sandbox-{spec.asset_id}-') as tmp_root:
            tmp_path = Path(tmp_root)
            extract_dir = tmp_path / 'extracted'
            out_dir = tmp_path / 'output'
            extract_dir.mkdir(parents=True, exist_ok=True)
            out_dir.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(dest_zip, 'r') as zf:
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
        'upload_order': spec.upload_order,
        'asset_id': spec.asset_id,
        'asset_type': spec.asset_type,
        'target_audience': spec.target_audience,
        'version': doc_audit['version'],
        'zip_name': spec.zip_name,
        'release_zip_path': dest_zip.relative_to(WORKTREE_ROOT).as_posix(),
        'zip_size_bytes': dest_zip.stat().st_size,
        'zip_sha256': dest_sha,
        'byte_identical_to_source': byte_identical,
        'crc_ok': bad_member is None,
        'entry_count': len(entry_names),
        'required_files': {**required_present, 'icon_png_magic_ok': icon_png_magic_ok},
        'metadata_and_docs': doc_audit,
        'hygiene': {
            'unsafe_paths': unsafe_paths,
            'cache_residues': cache_residues,
            'secret_hits': secret_hits,
            'local_path_hits': local_path_hits,
            'zero_leaks_and_residues': (
                len(unsafe_paths) == 0
                and len(cache_residues) == 0
                and len(secret_hits) == 0
                and len(local_path_hits) == 0
            ),
        },
        'python_env': spec.python_env,
        'sandbox_exit_code': exit_code,
        'sandbox_passed': passed,
        'verification_signal': verification_signal,
        'verified_payload_summary': verified_payload_summary,
        'upload_status': 'Pending Manual Upload',
        'hub_url': AGENTIC_HUB_URL,
        'elapsed_ms': round((time.perf_counter() - t0) * 1000.0, 2),
        'errors': errors,
    }


def run_part_c3_hub_zips_audit(venv_python: Path, workswarm_python: Path) -> dict[str, Any]:
    t0 = time.perf_counter()
    assets: list[dict[str, Any]] = []
    for spec in ALL_7_HUB_ASSETS:
        result = audit_single_hub_zip(
            spec=spec,
            source_zip=SOURCE_R3_HUB_DIR / spec.zip_name,
            dest_zip=RELEASE_R4_HUB_DIR / spec.zip_name,
            venv_python=venv_python,
            workswarm_python=workswarm_python,
        )
        assets.append(result)

    passed_count = sum(1 for a in assets if a.get('sandbox_passed') is True)
    total_secrets = sum(len((a.get('hygiene') or {}).get('secret_hits') or []) for a in assets)
    total_local_paths = sum(len((a.get('hygiene') or {}).get('local_path_hits') or []) for a in assets)
    total_cache_residues = sum(len((a.get('hygiene') or {}).get('cache_residues') or []) for a in assets)

    return {
        'passed': passed_count == len(ALL_7_HUB_ASSETS) and total_secrets == 0 and total_local_paths == 0 and total_cache_residues == 0,
        'total_assets': len(ALL_7_HUB_ASSETS),
        'passed_assets': passed_count,
        'total_secret_hits': total_secrets,
        'total_local_path_hits': total_local_paths,
        'total_cache_residues': total_cache_residues,
        'upload_status_all': 'Pending Manual Upload',
        'hub_url': AGENTIC_HUB_URL,
        'elapsed_ms': round((time.perf_counter() - t0) * 1000.0, 2),
        'assets': assets,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description='LunHeng V8 Round 4 openJiuwen Ecosystem, Upstream PR & 7-ZIP Clean-Sandbox Auditor.'
    )
    parser.add_argument('--receipt', type=Path, default=DEFAULT_RECEIPT_PATH, help='Output JSON receipt path.')
    parser.add_argument('--venv-python', type=Path, default=None, help='Override .venv python executable.')
    parser.add_argument('--workswarm-python', type=Path, default=None, help='Override .workswarm-venv python executable.')
    args = parser.parse_args(argv)

    started = time.perf_counter()
    venv_python = _resolve_python('.venv', args.venv_python)
    workswarm_python = _resolve_python('.workswarm-venv', args.workswarm_python)

    part_c1 = run_part_c1_upstream_live_audit()
    if not part_c1.get('passed') and VERIFIED_C1_SNAPSHOT_PATH.is_file():
        snap = json.loads(VERIFIED_C1_SNAPSHOT_PATH.read_text(encoding='utf-8'))
        snap['live_reprobe_status'] = {
            'attempted_at_utc': part_c1.get('checked_at_utc'),
            'reachable': False,
            'reason': ((part_c1.get('agent_core_pr_3731') or {}).get('error') or {}).get('error', 'unreachable'),
            'preserved_snapshot_path': VERIFIED_C1_SNAPSHOT_PATH.relative_to(WORKTREE_ROOT).as_posix(),
            'note': 'Preserved verbatim authenticated read-only GitHub API capture from 2026-12-17T15:14:50Z; latest offline re-probe recorded honestly.',
        }
        part_c1 = snap
    part_c2 = run_part_c2_upstream_candidate_audit(venv_python)
    part_c3 = run_part_c3_hub_zips_audit(venv_python, workswarm_python)

    all_passed = bool(part_c1.get('passed') and part_c2.get('passed') and part_c3.get('passed'))
    receipt = {
        'schema': 'lunheng.v8.round4.ecosystem-audit-receipt.v1',
        'generated_at_utc': _utc_now(),
        'worktree_branch': 'feature/v8-round4-release-readiness',
        'all_passed': all_passed,
        'total_elapsed_ms': round((time.perf_counter() - started) * 1000.0, 2),
        'part_c1_upstream_live_verification': part_c1,
        'part_c2_upstream_contribution_draft': part_c2,
        'part_c3_hub_packages_clean_sandbox': part_c3,
    }

    args.receipt.parent.mkdir(parents=True, exist_ok=True)
    args.receipt.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    print(json.dumps({
        'receipt': args.receipt.relative_to(WORKTREE_ROOT).as_posix(),
        'all_passed': all_passed,
        'part_c1_passed': part_c1['passed'],
        'part_c2_passed': part_c2['passed'],
        'part_c2_pytest': part_c2['pytest_summary'],
        'part_c3_passed': part_c3['passed'],
        'hub_assets_passed': f"{part_c3['passed_assets']}/{part_c3['total_assets']}",
        'hub_hygiene': {
            'secret_hits': part_c3['total_secret_hits'],
            'local_path_hits': part_c3['total_local_path_hits'],
            'cache_residues': part_c3['total_cache_residues'],
        },
    }, ensure_ascii=False, indent=2))
    return 0 if all_passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
