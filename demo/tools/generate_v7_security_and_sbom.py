# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Generate V7 CycloneDX 1.5 SBOM and combined V6+V7 Live Security Compliance Evidence.

Outputs (by default under `demo/evidence/security/`):
1. `sbom_v7.json` — CycloneDX 1.5 JSON SBOM enumerating ALL real installed distributions in
   the active `.venv` Python environment (`importlib.metadata.distributions()`), exact
   installed versions, declared licenses read strictly from dist-info metadata (`UNKNOWN`
   when absent — NEVER guessed), license distribution summary, and `LunHeng V7` (`Apache-2.0`).
2. `security_scan_v7.json` — Combined live programmatic audit receipt uniting:
   - V6 `prototype.security_audit.run_security_self_check()` (6 boundary invariants)
   - V7 `prototype.v7_security_compliance.run_v7_security_audit()` (12 multimodal & cross-paper invariants)
   - Zero-secret workspace scan + SHA-256 link to `sbom_v7.json`.
"""
from __future__ import annotations

import argparse
from collections import Counter
import contextlib
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import json
from pathlib import Path
import platform
import re
import sys
from typing import Any
import uuid

DEMO_ROOT = Path(__file__).resolve().parent.parent
if str(DEMO_ROOT) not in sys.path:
    sys.path.insert(0, str(DEMO_ROOT))

from prototype import security_audit, v7_security_compliance  # noqa: E402

SBOM_SCHEMA = 'lunheng.sbom.v7'
SCAN_RECEIPT_SCHEMA = 'lunheng.security-scan-receipt.v7'
DEFAULT_OUTPUT_DIR = DEMO_ROOT / 'evidence' / 'security'

_PEP503_NORM_RE = re.compile(r'[-_.]+')


def _normalize_pkg_name(name: str) -> str:
    return _PEP503_NORM_RE.sub('-', name.strip()).lower()


def extract_declared_license(meta: Any) -> tuple[str, str]:
    """Read declared license strictly from package metadata; mark 'UNKNOWN' if absent."""
    if meta is None:
        return 'UNKNOWN', 'absent'

    expr = (meta.get('License-Expression') or '').strip()
    if expr and expr.upper() not in ('UNKNOWN', 'NONE'):
        return expr, 'License-Expression'

    classifiers = [
        c.strip()
        for c in (meta.get_all('Classifier') or [])
        if isinstance(c, str) and c.strip().startswith('License ::')
    ]

    raw_license = (meta.get('License') or '').strip()
    if raw_license and raw_license.upper() not in ('UNKNOWN', 'NONE'):
        lines = [ln.strip() for ln in raw_license.splitlines() if ln.strip()]
        if len(lines) == 1 and len(lines[0]) <= 80 and not lines[0].lower().startswith('copyright'):
            return lines[0], 'License'

    if classifiers:
        leaves: list[str] = []
        for cls in classifiers:
            leaf = cls.split('::')[-1].strip()
            if leaf and leaf not in leaves:
                leaves.append(leaf)
        if leaves:
            return ' / '.join(leaves), 'Classifier'

    if raw_license and raw_license.upper() not in ('UNKNOWN', 'NONE'):
        lines = [ln.strip() for ln in raw_license.splitlines() if ln.strip()]
        if lines:
            first = lines[0]
            if (
                len(first) <= 80
                and not first.lower().startswith('copyright')
                and not set(first) <= set('=-_*#')
            ):
                return first, 'License'

    return 'UNKNOWN', 'absent'


def build_sbom_v7_payload() -> dict[str, Any]:
    """Build a deterministic CycloneDX 1.5 JSON SBOM from real installed distributions."""
    generated_at = datetime.now(timezone.utc).isoformat()
    seen: set[tuple[str, str]] = set()
    components: list[dict[str, Any]] = []
    license_counts: Counter[str] = Counter()
    source_counts: Counter[str] = Counter()
    unknown_packages: list[str] = []

    dists = list(importlib.metadata.distributions())
    sortable = []
    for dist in dists:
        meta = dist.metadata
        raw_name = (meta.get('Name') or '').strip() if meta is not None else ''
        if not raw_name:
            raw_name = getattr(dist, 'name', '') or 'unknown-package'
        version = str(dist.version or '0.0.0').strip()
        norm_name = _normalize_pkg_name(raw_name)
        sortable.append((norm_name, version, raw_name, dist))

    sortable.sort(key=lambda item: (item[0], item[1], item[2]))

    for norm_name, version, raw_name, dist in sortable:
        dedup_key = (norm_name, version)
        if dedup_key in seen:
            continue
        seen.add(dedup_key)

        meta = dist.metadata
        declared_license, license_source = extract_declared_license(meta)
        license_counts[declared_license] += 1
        source_counts[license_source] += 1
        if declared_license == 'UNKNOWN':
            unknown_packages.append(raw_name)

        purl = f'pkg:pypi/{norm_name}@{version}'
        if license_source == 'License-Expression':
            cdx_licenses = [{'expression': declared_license}]
        else:
            cdx_licenses = [{'license': {'name': declared_license}}]

        component: dict[str, Any] = {
            'type': 'library',
            'bom-ref': purl,
            'purl': purl,
            'name': raw_name,
            'version': version,
            'declared_license': declared_license,
            'license_source': license_source,
            'licenses': cdx_licenses,
            'properties': [
                {'name': 'lunheng:license_source', 'value': license_source},
            ],
        }
        summary_text = (meta.get('Summary') or '').strip() if meta is not None else ''
        if summary_text:
            component['description'] = summary_text[:240]
        components.append(component)

    fingerprint_basis = json.dumps(
        [(c['bom-ref'], c['declared_license']) for c in components],
        ensure_ascii=False,
        separators=(',', ':'),
    )
    serial_uuid = uuid.uuid5(uuid.NAMESPACE_URL, f'lunheng:v7:sbom:{fingerprint_basis}')

    by_license = dict(
        sorted(license_counts.items(), key=lambda kv: (-kv[1], kv[0].casefold()))
    )
    unknown_count = len(unknown_packages)
    declared_count = len(components) - unknown_count

    return {
        'bomFormat': 'CycloneDX',
        'specVersion': '1.5',
        'serialNumber': f'urn:uuid:{serial_uuid}',
        'version': 1,
        'metadata': {
            'timestamp': generated_at,
            'tools': [
                {
                    'vendor': 'LunHeng',
                    'name': 'generate_v7_security_and_sbom.py',
                    'version': 'V7',
                }
            ],
            'component': {
                'type': 'application',
                'bom-ref': 'pkg:github/abzzyyxcpht/LunHeng@V7',
                'name': 'LunHeng',
                'version': 'V7',
                'description': 'LunHeng Flagship V7 (论衡) — Multimodal & Cross-Paper Verifiable Scientific Audit Agent',
                'licenses': [{'license': {'id': 'Apache-2.0'}}],
            },
            'properties': [
                {'name': 'lunheng:schema', 'value': SBOM_SCHEMA},
                {'name': 'lunheng:python_version', 'value': platform.python_version()},
                {'name': 'lunheng:platform', 'value': platform.platform()},
                {'name': 'lunheng:component_count', 'value': str(len(components))},
                {'name': 'lunheng:declared_license_count', 'value': str(declared_count)},
                {'name': 'lunheng:unknown_license_count', 'value': str(unknown_count)},
                {'name': 'lunheng:license_policy', 'value': 'metadata-only; absent marked UNKNOWN, never guessed'},
            ],
        },
        'components': components,
        'license_summary': {
            'total_components': len(components),
            'declared_count': declared_count,
            'unknown_count': unknown_count,
            'unknown_packages': sorted(unknown_packages, key=str.casefold),
            'by_license_source': dict(sorted(source_counts.items())),
            'by_license': by_license,
        },
    }


def _write_json(path: Path, payload: dict[str, Any]) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(payload, ensure_ascii=False, indent=2) + '\n'
    data = raw.encode('utf-8')
    path.write_bytes(data)
    return hashlib.sha256(data).hexdigest()


def generate_v7_deliverables(
    output_dir: str | Path | None = None,
    *,
    demo_root: str | Path | None = None,
) -> dict[str, Any]:
    """Generate `sbom_v7.json` and `security_scan_v7.json` in `output_dir`."""
    out_dir = Path(output_dir).resolve() if output_dir is not None else DEFAULT_OUTPUT_DIR
    root = Path(demo_root).resolve() if demo_root is not None else DEMO_ROOT

    sbom_path = out_dir / 'sbom_v7.json'
    scan_path = out_dir / 'security_scan_v7.json'

    sbom_payload = build_sbom_v7_payload()
    sbom_sha256 = _write_json(sbom_path, sbom_payload)

    v6_check = security_audit.run_security_self_check(demo_root=root)
    v7_check = v7_security_compliance.run_v7_security_audit(workspace_root=root)

    v6_passed = int(v6_check['passed_count'])
    v6_total = int(v6_check['total_checks'])
    v7_passed = int(v7_check['passed_checks'])
    v7_total = int(v7_check['total_checks'])
    workspace_secret_hits = max(
        int(v6_check['workspace_secret_scan']['secret_hits_count']),
        int(v7_check['workspace_secret_hits']),
    )
    all_passed = bool(v6_check['all_passed'] and v7_check['all_passed'] and workspace_secret_hits == 0)

    scan_receipt = {
        'schema': SCAN_RECEIPT_SCHEMA,
        'v6_audit_schema': security_audit.SCHEMA,
        'v7_compliance_schema': v7_security_compliance.SCHEMA,
        'generated_at_utc': datetime.now(timezone.utc).isoformat(),
        'project': {
            'name': 'LunHeng',
            'version': 'V7',
            'license': 'Apache-2.0',
        },
        'sbom_artifact': {
            'filename': sbom_path.name,
            'sha256': sbom_sha256,
            'bomFormat': sbom_payload['bomFormat'],
            'specVersion': sbom_payload['specVersion'],
            'total_components': sbom_payload['license_summary']['total_components'],
            'unknown_license_count': sbom_payload['license_summary']['unknown_count'],
        },
        'summary': {
            'v6_passed_checks': v6_passed,
            'v6_total_checks': v6_total,
            'v7_passed_checks': v7_passed,
            'v7_total_checks': v7_total,
            'combined_passed_checks': v6_passed + v7_passed,
            'combined_total_checks': v6_total + v7_total,
            'workspace_secret_hits': workspace_secret_hits,
            'all_passed': all_passed,
        },
        'v6_self_check': v6_check,
        'v7_security_compliance': v7_check,
        'all_passed': all_passed,
        'workspace_secret_hits': workspace_secret_hits,
        'honesty_notice': v7_security_compliance.HONESTY_NOTICE,
    }
    scan_sha256 = _write_json(scan_path, scan_receipt)

    return {
        'sbom_path': str(sbom_path),
        'sbom_sha256': sbom_sha256,
        'scan_path': str(scan_path),
        'scan_sha256': scan_sha256,
        'total_components': sbom_payload['license_summary']['total_components'],
        'unknown_license_count': sbom_payload['license_summary']['unknown_count'],
        'v6_passed_checks': v6_passed,
        'v6_total_checks': v6_total,
        'v7_passed_checks': v7_passed,
        'v7_total_checks': v7_total,
        'combined_passed_checks': v6_passed + v7_passed,
        'combined_total_checks': v6_total + v7_total,
        'all_passed': all_passed,
        'workspace_secret_hits': workspace_secret_hits,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description='Generate LunHeng V7 CycloneDX 1.5 SBOM and combined V6+V7 live Security Scan evidence.'
    )
    parser.add_argument(
        '--output-dir',
        type=str,
        default=str(DEFAULT_OUTPUT_DIR),
        help='Directory to write sbom_v7.json and security_scan_v7.json (default: demo/evidence/security).',
    )
    parser.add_argument(
        '--demo-root',
        type=str,
        default=str(DEMO_ROOT),
        help='LunHeng demo root directory to scan (default: demo/).',
    )
    parser.add_argument(
        '--json',
        action='store_true',
        help='Print machine-readable JSON summary to stdout.',
    )
    args = parser.parse_args(argv)

    if args.json:
        with contextlib.redirect_stdout(sys.stderr):
            summary = generate_v7_deliverables(output_dir=args.output_dir, demo_root=args.demo_root)
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        summary = generate_v7_deliverables(output_dir=args.output_dir, demo_root=args.demo_root)
        print(
            f"[LunHeng V7 Security & SBOM] "
            f"components={summary['total_components']} "
            f"(unknown_license={summary['unknown_license_count']}) | "
            f"v6={summary['v6_passed_checks']}/{summary['v6_total_checks']} | "
            f"v7={summary['v7_passed_checks']}/{summary['v7_total_checks']} | "
            f"combined={summary['combined_passed_checks']}/{summary['combined_total_checks']} "
            f"all_passed={summary['all_passed']} | "
            f"secret_hits={summary['workspace_secret_hits']}"
        )
        print(f"  SBOM: {summary['sbom_path']} (sha256={summary['sbom_sha256'][:16]}...)")
        print(f"  SCAN: {summary['scan_path']} (sha256={summary['scan_sha256'][:16]}...)")
    return 0 if summary['all_passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
