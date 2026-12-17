# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Live Open-Research Snapshot Harvester for LunHeng (论衡) V8.0.

Executes REAL allowlisted HTTPS queries (`allow_network=True`) against Crossref,
arXiv Atom API, NCBI PMC Open Access E-utilities (esummary + efetch JATS XML),
and an honest live probe against OpenAlex, plus SHA-256-verified loading of
bundled CC BY 4.0 real arXiv LaTeX sources.

Persists the verified snapshot to:
  `demo/evidence/benchmark/v8_open_research_corpus.json`

Integrity rules:
- NEVER fabricates responses, DOIs, licenses, timestamps, or fulltext.
- Records exact UTC timestamps, allowlisted source URLs, HTTP statuses,
  classified licenses, SHA-256 digests, and honest error/timeout statuses
  (e.g. `network_timeout` if OpenAlex TLS times out).
- Uses a dedicated V8 SQLite WAL cache (`demo/.local/open_research_cache.sqlite3`)
  with checkpoint/resume and immutable `open_research_audit_log`.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from typing import Any

TOOLS_DIR = Path(__file__).resolve().parent
DEMO_ROOT = TOOLS_DIR.parent
if str(DEMO_ROOT) not in sys.path:
    sys.path.insert(0, str(DEMO_ROOT))

from prototype.open_research_adapter import (
    ADAPTER_SCHEMA,
    DEFAULT_CACHE_DB_PATH,
    DEFAULT_SNAPSHOT_PATH,
    OpenResearchRouter,
    TokenBucketRateLimiter,
)
from prototype.open_research_provenance import (
    PROVENANCE_SCHEMA,
    sha256_canonical_json,
    utc_now_iso,
)

CORPUS_SCHEMA = 'lunheng.open-research-corpus.v8'

DEFAULT_HARVEST_PLAN: list[dict[str, Any]] = [
    # 1. Crossref real DOI metadata records (open proceedings + non-OA Nature)
    {
        'item_key': 'crossref::qasper',
        'provider': 'crossref',
        'identifier': '10.18653/v1/2021.naacl-main.365',
        'label': 'QASPER (NAACL 2021 Crossref)',
    },
    {
        'item_key': 'crossref::scifact',
        'provider': 'crossref',
        'identifier': '10.18653/v1/2020.emnlp-main.609',
        'label': 'SciFact (EMNLP 2020 Crossref)',
    },
    {
        'item_key': 'crossref::nature_non_oa',
        'provider': 'crossref',
        'identifier': '10.1038/nature14539',
        'label': 'Deep Learning Nature 2015 (Non-OA metadata_only control)',
    },
    # 2. arXiv Atom API records (including explicit multi-version evolution pairs)
    {
        'item_key': 'arxiv::qasper_v1',
        'provider': 'arxiv',
        'identifier': '2105.03011v1',
        'label': 'QASPER arXiv v1',
    },
    {
        'item_key': 'arxiv::scifact_v1',
        'provider': 'arxiv',
        'identifier': '2004.14974v1',
        'label': 'SciFact arXiv v1',
    },
    {
        'item_key': 'arxiv::scifact_v6',
        'provider': 'arxiv',
        'identifier': '2004.14974v6',
        'label': 'SciFact arXiv v6',
    },
    {
        'item_key': 'arxiv::casimir_v1',
        'provider': 'arxiv',
        'identifier': '2403.00241v1',
        'label': 'CASIMIR arXiv v1',
    },
    {
        'item_key': 'arxiv::casimir_v2',
        'provider': 'arxiv',
        'identifier': '2403.00241v2',
        'label': 'CASIMIR arXiv v2',
    },
    {
        'item_key': 'arxiv::aries_v2',
        'provider': 'arxiv',
        'identifier': '2306.12587v2',
        'label': 'ARIES arXiv v2',
    },
    # 3. PMC Open Access JATS XML real CC-BY biomedical papers (live esummary + efetch XML)
    {
        'item_key': 'pmc_oa::plos_1',
        'provider': 'pmc_oa',
        'identifier': 'PMC13872866',
        'label': 'PMC OA Biomedical ML Study 1 (PLOS ONE CC BY 4.0)',
    },
    {
        'item_key': 'pmc_oa::plos_2',
        'provider': 'pmc_oa',
        'identifier': 'PMC13869137',
        'label': 'PMC OA Biomedical ML Study 2 (PLOS ONE CC BY 4.0)',
    },
    {
        'item_key': 'pmc_oa::plos_3',
        'provider': 'pmc_oa',
        'identifier': 'PMC13869155',
        'label': 'PMC OA Biomedical ML Study 3 (PLOS ONE CC BY 4.0)',
    },
    # 4. Bundled CC BY 4.0 real arXiv LaTeX fulltext archives (SHA-256 verified)
    {
        'item_key': 'local::qasper_ccby',
        'provider': 'local_authorized',
        'identifier': '2105.03011v1',
        'label': 'QASPER Bundled CC BY 4.0 LaTeX Fulltext',
    },
    {
        'item_key': 'local::scifact_ccby',
        'provider': 'local_authorized',
        'identifier': '2004.14974v6',
        'label': 'SciFact Bundled CC BY 4.0 LaTeX Fulltext',
    },
    {
        'item_key': 'local::casimir_ccby',
        'provider': 'local_authorized',
        'identifier': '2403.00241v2',
        'label': 'CASIMIR Bundled CC BY 4.0 LaTeX Fulltext',
    },
    {
        'item_key': 'local::aries_ccby',
        'provider': 'local_authorized',
        'identifier': '2306.12587v2',
        'label': 'ARIES Bundled CC BY 4.0 LaTeX Fulltext',
    },
    {
        'item_key': 'local::marg_ccby',
        'provider': 'local_authorized',
        'identifier': '2401.04259v1',
        'label': 'MARG Bundled CC BY 4.0 LaTeX Fulltext',
    },
]

OPENALEX_PROBE_ITEM: dict[str, Any] = {
    'item_key': 'openalex::probe_qasper',
    'provider': 'openalex',
    'identifier': '10.18653/v1/2021.naacl-main.365',
    'label': 'OpenAlex Live Connectivity & Metadata Probe (QASPER DOI)',
}


def run_live_harvest(
    *,
    output_path: Path = DEFAULT_SNAPSHOT_PATH,
    cache_db_path: Path = DEFAULT_CACHE_DB_PATH,
    job_id: str | None = None,
    resume: bool = True,
    timeout_s: float = 15.0,
    openalex_timeout_s: float = 8.0,
) -> dict[str, Any]:
    """Execute genuine live harvesting across allowlisted open-research APIs and save snapshot."""
    started_at = utc_now_iso()
    effective_job_id = job_id or f'v8-harvest-{datetime.now(timezone.utc).strftime("%Y%m%d")}'

    limiter = TokenBucketRateLimiter(
        per_host_rates={
            'api.crossref.org': (1.5, 2.0),
            'export.arxiv.org': (0.34, 1.0),
            'eutils.ncbi.nlm.nih.gov': (1.5, 2.0),
            'api.openalex.org': (1.0, 1.0),
        }
    )

    router = OpenResearchRouter(
        cache_db_path=cache_db_path,
        rate_limiter=limiter,
        timeout_s=timeout_s,
        max_retries=2,
        backoff_base_s=0.8,
        resolve_dns=False,
    )

    batch_result = router.harvest_batch(
        DEFAULT_HARVEST_PLAN,
        job_id=effective_job_id,
        allow_network=True,
        resume=resume,
        force_refresh=not resume,
    )
    records: list[dict[str, Any]] = list(batch_result['records'])

    # Honest OpenAlex live probe with bounded timeout & max_retries=1 so timeouts surface cleanly
    openalex_router = OpenResearchRouter(
        cache_db_path=cache_db_path,
        rate_limiter=limiter,
        timeout_s=openalex_timeout_s,
        max_retries=1,
        backoff_base_s=0.5,
        resolve_dns=False,
    )
    oa_record = openalex_router.fetch_record(
        OPENALEX_PROBE_ITEM['identifier'],
        provider='openalex',
        allow_network=True,
        bypass_cache=True,
    )
    oa_record['harvest_item_key'] = OPENALEX_PROBE_ITEM['item_key']
    oa_record['harvest_label'] = OPENALEX_PROBE_ITEM['label']
    records.append(oa_record)

    finished_at = utc_now_iso()

    provider_summary: dict[str, dict[str, Any]] = {}
    access_level_counts = Counter()
    license_counts = Counter()
    status_counts = Counter()

    for rec in records:
        prov_name = str(rec.get('provider') or 'unknown')
        fstatus = str(rec.get('fetch_status') or 'unknown')
        alevel = str(rec.get('access_level') or 'unavailable_restricted')
        lic = str((rec.get('provenance') or {}).get('license') or 'unknown')
        http_code = rec.get('http_status')

        access_level_counts[alevel] += 1
        license_counts[lic] += 1
        status_counts[fstatus] += 1

        bucket = provider_summary.setdefault(
            prov_name,
            {
                'total': 0,
                'ok_or_local': 0,
                'statuses': {},
                'http_statuses': {},
                'access_levels': {},
                'can_verify_fulltext_count': 0,
            },
        )
        bucket['total'] += 1
        if fstatus in ('ok', 'cached', 'local_loaded'):
            bucket['ok_or_local'] += 1
        bucket['statuses'][fstatus] = bucket['statuses'].get(fstatus, 0) + 1
        http_key = str(http_code) if http_code is not None else 'none'
        bucket['http_statuses'][http_key] = bucket['http_statuses'].get(http_key, 0) + 1
        bucket['access_levels'][alevel] = bucket['access_levels'].get(alevel, 0) + 1
        if rec.get('can_verify_fulltext'):
            bucket['can_verify_fulltext_count'] += 1

    audit_chain = router.store.verify_audit_chain()
    audit_entries = router.list_audit_log(limit=200)

    snapshot: dict[str, Any] = {
        'schema': CORPUS_SCHEMA,
        'adapter_schema': ADAPTER_SCHEMA,
        'provenance_schema': PROVENANCE_SCHEMA,
        'job_id': effective_job_id,
        'harvest_started_at_utc': started_at,
        'harvest_finished_at_utc': finished_at,
        'total_records': len(records),
        'provider_summary': provider_summary,
        'access_level_summary': dict(access_level_counts),
        'license_summary': dict(license_counts),
        'fetch_status_summary': dict(status_counts),
        'audit_log_summary': {
            'total_entries': len(audit_entries),
            'hash_chain_valid': audit_chain['valid'],
            'head_hash': audit_chain.get('head_hash', ''),
        },
        'honesty_notice': (
            '本开放研究快照由真实白名单 HTTPS 请求与内置 SHA-256 校验开源归档生成，'
            '所有时间戳、URL、HTTP 状态、许可分类与失败/超时状态均如实记录，零伪造、零绕过付费墙。'
        ),
        'records': records,
    }
    snapshot['snapshot_sha256'] = sha256_canonical_json(records)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding='utf-8')
    return snapshot


def main() -> int:
    parser = argparse.ArgumentParser(description='Harvest real V8 open-research snapshot.')
    parser.add_argument('--output', type=Path, default=DEFAULT_SNAPSHOT_PATH)
    parser.add_argument('--cache-db', type=Path, default=DEFAULT_CACHE_DB_PATH)
    parser.add_argument('--job-id', type=str, default=None)
    parser.add_argument('--no-resume', action='store_true')
    args = parser.parse_args()

    snap = run_live_harvest(
        output_path=args.output,
        cache_db_path=args.cache_db,
        job_id=args.job_id,
        resume=not args.no_resume,
    )
    print(json.dumps({
        'output': str(args.output),
        'total_records': snap['total_records'],
        'provider_summary': snap['provider_summary'],
        'access_level_summary': snap['access_level_summary'],
        'license_summary': snap['license_summary'],
        'fetch_status_summary': snap['fetch_status_summary'],
        'audit_log_summary': snap['audit_log_summary'],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
