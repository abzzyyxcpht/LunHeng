# Copyright (c) 2026 LunHeng Team. Apache-2.0.
"""Independent V5 clean-environment auditor for all 6 LunHeng openJiuwen Agentic Hub ZIP packages.

For each packaged ZIP in ``demo/evidence/ecosystem/hub_packages/``:
  1. Verifies archive integrity (CRC via ``ZipFile.testzip() is None``), size, SHA-256,
     safe member paths (no zip-slip), required Hub files (``SKILL.md``, ``icon.png`` with
     valid PNG magic header, ``LICENSE``, and bundled verify script), zero build/log
     artifacts (``__pycache__``, ``.pyc``, ``.log``), and zero secret tokens
     (``oc_sk_``, ``gho_``, ``ghp_``, ``sk-ant-``).
  2. Extracts the ZIP into an isolated fresh ``%TEMP%`` directory and executes the bundled
     verify script directly from that clean extracted directory with credential environment
     variables stripped (using ``.workswarm-venv`` for ``evidence-gated-review-swarm.zip``
     and ``.venv`` for the remaining 5 packages).
  3. Verifies exit code 0 and positive verification payload (``ok == true`` or
     ``cli.verified == true`` with lossless MCP checks).
  4. Writes a structured audit receipt to ``demo/evidence/ecosystem/v5_clean_env_audit.json``.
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
import subprocess
import sys
import tempfile
import time
from typing import Any
import zipfile

DEMO_ROOT = Path(__file__).resolve().parents[1]
HUB_PACKAGES_DIR = DEMO_ROOT / 'evidence' / 'ecosystem' / 'hub_packages'
DEFAULT_OUTPUT = DEMO_ROOT / 'evidence' / 'ecosystem' / 'v5_clean_env_audit.json'

PNG_MAGIC = b'\x89PNG\r\n\x1a\n'
SECRET_PATTERNS: tuple[str, ...] = ('oc_sk_', 'gho_', 'ghp_', 'sk-ant-')
DISALLOWED_SUFFIXES: tuple[str, ...] = ('.pyc', '.pyo', '.log')
CREDENTIAL_ENV_MARKERS: tuple[str, ...] = (
    'API_KEY',
    'API_TOKEN',
    'ACCESS_TOKEN',
    'SECRET',
    'PASSWORD',
    'CREDENTIAL',
    'AUTH_TOKEN',
)


@dataclass(frozen=True)
class AssetSpec:
    asset_id: str
    asset_type: str
    zip_name: str
    verify_script: str
    python_env: str
    needs_repo: bool = False


HUB_ASSETS: tuple[AssetSpec, ...] = (
    AssetSpec(
        asset_id='research-source-audit',
        asset_type='Skill',
        zip_name='research-source-audit.zip',
        verify_script='scripts/verify_asset.py',
        python_env='.venv',
        needs_repo=True,
    ),
    AssetSpec(
        asset_id='verbatim-evidence-rail-plugin',
        asset_type='Plugin',
        zip_name='verbatim-evidence-rail-plugin.zip',
        verify_script='scripts/verify_plugin.py',
        python_env='.venv',
    ),
    AssetSpec(
        asset_id='evidence-gated-review-swarm',
        asset_type='SwarmSkill',
        zip_name='evidence-gated-review-swarm.zip',
        verify_script='scripts/verify_swarmskill.py',
        python_env='.workswarm-venv',
    ),
    AssetSpec(
        asset_id='academic-citation-connector',
        asset_type='Connector',
        zip_name='academic-citation-connector.zip',
        verify_script='scripts/verify_connector.py',
        python_env='.venv',
    ),
    AssetSpec(
        asset_id='scientific-reproducibility-expert',
        asset_type='Expert',
        zip_name='scientific-reproducibility-expert.zip',
        verify_script='scripts/verify_expert.py',
        python_env='.venv',
    ),
    AssetSpec(
        asset_id='research-audit-expert-team',
        asset_type='Expert Team',
        zip_name='research-audit-expert-team.zip',
        verify_script='scripts/verify_expert_team.py',
        python_env='.venv',
    ),
)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(65536), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _resolve_python(demo_root: Path, env_name: str) -> Path:
    candidates = (
        demo_root / env_name / 'Scripts' / 'python.exe',
        demo_root / env_name / 'bin' / 'python',
    )
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise FileNotFoundError(f'Missing Python interpreter for {env_name} under {demo_root}')


def _clean_subprocess_env() -> dict[str, str]:
    env: dict[str, str] = {}
    for key, value in os.environ.items():
        upper = key.upper()
        if upper == 'PYTHONPATH':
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
    if any(normalized.endswith(suffix) for suffix in DISALLOWED_SUFFIXES):
        return True
    return False


def _scan_bytes_for_secrets(member_name: str, data: bytes) -> list[dict[str, str]]:
    hits: list[dict[str, str]] = []
    for token in SECRET_PATTERNS:
        if token.encode('utf-8') in data:
            hits.append({'member': member_name, 'pattern': token})
    # Also inspect nested ZIP archives (e.g., examples/auditprobe-*.zip) defensively.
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


def _evaluate_verification_payload(spec: AssetSpec, payload: dict[str, Any]) -> tuple[bool, str, dict[str, Any]]:
    if spec.asset_id == 'research-source-audit':
        cli_block = payload.get('cli') if isinstance(payload.get('cli'), dict) else {}
        fastmcp_block = payload.get('fastmcp') if isinstance(payload.get('fastmcp'), dict) else {}
        native_block = payload.get('native_mcp') if isinstance(payload.get('native_mcp'), dict) else {}
        passed = (
            cli_block.get('verified') is True
            and cli_block.get('defect_exit_code') == 1
            and cli_block.get('closed') == 1
            and fastmcp_block.get('matches_direct') is True
            and fastmcp_block.get('survives_invalid_input') is True
            and native_block.get('matches_direct') is True
            and native_block.get('survives_invalid_input') is True
            and payload.get('provider_calls') == 0
        )
        signal = (
            f"cli.verified={cli_block.get('verified')}, "
            f"fastmcp.matches_direct={fastmcp_block.get('matches_direct')}, "
            f"native_mcp.matches_direct={native_block.get('matches_direct')}, "
            f"provider_calls={payload.get('provider_calls')}"
        )
        summary = {
            'schema': payload.get('schema'),
            'provider_calls': payload.get('provider_calls'),
            'cli': cli_block,
            'fastmcp': fastmcp_block,
            'native_mcp': native_block,
        }
        return passed, signal, summary

    ok_flag = payload.get('ok') is True
    summary: dict[str, Any] = {'ok': payload.get('ok')}
    for key in (
        'schema',
        'version',
        'asset',
        'kind',
        'plugin',
        'swarmskill',
        'expert_team',
        'provider_calls',
        'external_network_calls',
        'inherits_openjiuwen_agent_rail',
        'phase1_llm_calls',
        'wal_resume_llm_calls',
        'verified_findings',
        'disputed_findings_preserved',
        'track_a_specialists',
        'track_b_specialists',
        'verbatim_gate_required',
        'one_vote_veto_enforced',
        'llm_cannot_close_deterministic',
    ):
        if key in payload:
            summary[key] = payload[key]
    return ok_flag, f'ok={payload.get("ok")}', summary


def audit_single_asset(spec: AssetSpec, demo_root: Path, packages_dir: Path) -> dict[str, Any]:
    started = time.perf_counter()
    zip_path = packages_dir / spec.zip_name
    errors: list[str] = []

    if not zip_path.is_file():
        return {
            'asset_id': spec.asset_id,
            'asset_type': spec.asset_type,
            'zip_name': spec.zip_name,
            'exists': False,
            'passed': False,
            'errors': [f'Missing Hub ZIP package: {spec.zip_name}'],
            'elapsed_ms': round((time.perf_counter() - started) * 1000.0, 2),
        }

    zip_size = zip_path.stat().st_size
    zip_sha256 = _sha256_file(zip_path)

    bad_member: str | None = None
    entry_names: list[str] = []
    unsafe_paths: list[str] = []
    disallowed_entries: list[str] = []
    secret_hits: list[dict[str, str]] = []
    required_files = ('SKILL.md', 'icon.png', 'LICENSE', spec.verify_script)
    required_present: dict[str, bool] = {req: False for req in required_files}
    icon_png_magic_ok = False
    skill_md_non_empty = False
    license_non_empty = False

    with zipfile.ZipFile(zip_path, 'r') as zf:
        bad_member = zf.testzip()
        if bad_member is not None:
            errors.append(f'CRC check failed on member: {bad_member}')

        infos = zf.infolist()
        for info in infos:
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
        errors.append(f'Unsafe ZIP member paths detected: {unsafe_paths}')
    if disallowed_entries:
        errors.append(f'Disallowed artifacts in ZIP: {disallowed_entries}')
    if secret_hits:
        errors.append(f'Secret token matches detected: {secret_hits}')

    exit_code: int | None = None
    verify_passed = False
    verification_signal = 'not_executed'
    verified_payload_summary: dict[str, Any] = {}
    portable_cmd: list[str] = []
    stderr_tail = ''

    if not errors:
        python_exe = _resolve_python(demo_root, spec.python_env)
        with tempfile.TemporaryDirectory(prefix=f'lunheng-clean-{spec.asset_id}-') as tmp_root:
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
            portable_cmd = [f'{spec.python_env}/python', '-B', '-X', 'utf8', f'<TEMP_EXTRACT>/{spec.verify_script}']
            if spec.needs_repo:
                cmd.extend(['--repo', str(demo_root)])
                portable_cmd.extend(['--repo', '<DEMO_ROOT>'])
            cmd.extend(['--output', str(output_json)])
            portable_cmd.extend(['--output', f'<TEMP_OUT>/{output_json.name}'])

            proc = subprocess.run(
                cmd,
                cwd=str(extract_dir),
                env=_clean_subprocess_env(),
                capture_output=True,
                text=True,
                encoding='utf-8',
                errors='replace',
                timeout=180,
            )
            exit_code = proc.returncode
            stderr_tail = proc.stderr.strip()[-400:] if proc.stderr else ''

            if exit_code != 0:
                errors.append(f'Verify script exited with code {exit_code}: {stderr_tail or proc.stdout.strip()[-300:]}')
            elif not output_json.is_file():
                errors.append('Verify script succeeded but did not write --output JSON receipt')
            else:
                payload = json.loads(output_json.read_text(encoding='utf-8'))
                verify_passed, verification_signal, verified_payload_summary = _evaluate_verification_payload(
                    spec, payload
                )
                if not verify_passed:
                    errors.append(f'Verification payload check failed: {verification_signal}')

    elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
    passed = (len(errors) == 0) and verify_passed and (exit_code == 0)

    return {
        'asset_id': spec.asset_id,
        'asset_type': spec.asset_type,
        'zip_name': spec.zip_name,
        'zip_size_bytes': zip_size,
        'zip_sha256': zip_sha256,
        'crc_ok': bad_member is None,
        'bad_member': bad_member,
        'entry_count': len(entry_names),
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
        'verify_script': spec.verify_script,
        'clean_extract_command': portable_cmd,
        'exit_code': exit_code,
        'verification_signal': verification_signal,
        'verified_payload_summary': verified_payload_summary,
        'elapsed_ms': elapsed_ms,
        'passed': passed,
        'errors': errors,
    }


def run_audit(demo_root: Path = DEMO_ROOT, packages_dir: Path = HUB_PACKAGES_DIR) -> dict[str, Any]:
    total_started = time.perf_counter()
    results = [audit_single_asset(spec, demo_root, packages_dir) for spec in HUB_ASSETS]
    expected_zips = {spec.zip_name for spec in HUB_ASSETS}
    actual_zips = {p.name for p in packages_dir.glob('*.zip')} if packages_dir.is_dir() else set()
    unexpected_zips = sorted(actual_zips - expected_zips)

    assets_verified = sum(1 for item in results if item['passed'])
    secrets_found_total = sum(len(item.get('secret_hits', [])) for item in results)
    disallowed_entries_total = sum(len(item.get('disallowed_entries', [])) for item in results)
    all_passed = (
        assets_verified == len(HUB_ASSETS)
        and secrets_found_total == 0
        and disallowed_entries_total == 0
        and len(unexpected_zips) == 0
    )

    return {
        'schema_version': 'lunheng.v5.clean-env-audit.v1',
        'audited_at_utc': datetime.now(timezone.utc).isoformat(),
        'all_passed': all_passed,
        'assets_expected': len(HUB_ASSETS),
        'assets_verified': assets_verified,
        'secrets_found_total': secrets_found_total,
        'disallowed_entries_total': disallowed_entries_total,
        'secret_patterns_checked': list(SECRET_PATTERNS),
        'hub_packages_dir': 'evidence/ecosystem/hub_packages',
        'unexpected_zips': unexpected_zips,
        'total_elapsed_ms': round((time.perf_counter() - total_started) * 1000.0, 2),
        'assets': results,
    }


def repack_hub_packages(
    demo_root: Path = DEMO_ROOT,
    packages_dir: Path = HUB_PACKAGES_DIR,
) -> list[dict[str, Any]]:
    """Deterministically pack all 6 `demo/ecosystem/<asset_id>/` directories into clean Hub ZIPs."""
    eco_root = demo_root / 'ecosystem'
    packages_dir.mkdir(parents=True, exist_ok=True)
    packed: list[dict[str, Any]] = []
    for spec in HUB_ASSETS:
        src_dir = eco_root / spec.asset_id
        if not src_dir.is_dir():
            raise FileNotFoundError(f'Missing ecosystem asset directory: {src_dir}')
        zip_path = packages_dir / spec.zip_name
        files = sorted(
            p for p in src_dir.rglob('*')
            if p.is_file()
            and not any(part.startswith('.') or part == '__pycache__' for part in p.relative_to(src_dir).parts)
            and not _is_disallowed_entry(p.relative_to(src_dir).as_posix())
        )
        with zipfile.ZipFile(zip_path, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
            for file_path in files:
                rel = file_path.relative_to(src_dir).as_posix()
                info = zipfile.ZipInfo(rel, date_time=(2026, 12, 14, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                zf.writestr(info, file_path.read_bytes())
        packed.append({
            'asset_id': spec.asset_id,
            'zip_name': spec.zip_name,
            'entry_count': len(files),
            'size_bytes': zip_path.stat().st_size,
            'sha256': _sha256_file(zip_path),
        })
    return packed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Audit all 6 LunHeng openJiuwen Hub ZIPs in isolated temp dirs.')
    parser.add_argument('--output', type=Path, default=DEFAULT_OUTPUT, help='Output JSON receipt path.')
    parser.add_argument('--repack', action='store_true', help='Re-pack all 6 Hub ZIPs from demo/ecosystem/ before auditing.')
    parser.add_argument('--json', action='store_true', help='Print full JSON receipt to stdout.')
    args = parser.parse_args(argv)

    if args.repack:
        repack_hub_packages(DEMO_ROOT, HUB_PACKAGES_DIR)

    report = run_audit(DEMO_ROOT, HUB_PACKAGES_DIR)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(
            f"LunHeng V5 Ecosystem Clean-Env Audit: "
            f"{report['assets_verified']}/{report['assets_expected']} PASS "
            f"(secrets={report['secrets_found_total']}, disallowed={report['disallowed_entries_total']}, "
            f"elapsed={report['total_elapsed_ms']} ms)"
        )
        for item in report['assets']:
            status = 'PASS' if item['passed'] else 'FAIL'
            print(
                f"  [{status}] {item['asset_id']} ({item['asset_type']}) | "
                f"env={item['python_env']} | size={item.get('zip_size_bytes')}B | "
                f"entries={item.get('entry_count')} | sha256={str(item.get('zip_sha256', ''))[:12]}... | "
                f"rc={item.get('exit_code')} | {item.get('verification_signal')} | {item.get('elapsed_ms')}ms"
            )
            for err in item.get('errors', []):
                print(f"         ERROR: {err}")
        print(f"Receipt written: {args.output}")
    return 0 if report['all_passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
