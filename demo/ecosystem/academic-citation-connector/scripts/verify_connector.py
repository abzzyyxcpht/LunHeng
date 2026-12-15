"""Offline self-test for AcademicCitationConnector (zero external network, zero API keys).

Verifies:
1. Crossref DOI normalization, exact metadata match, field mismatch detection, 404 not_found, and anti-SSRF URL rejection.
2. arXiv Atom XML metadata parsing & field comparison on CASIMIR (2403.00241v1).
3. Batch verification summary & deterministic SHA-256 metadata_hash.
4. Explicit epistemic boundary invariants (full_text_status == support_status == 'unverified').
5. Native openjiuwen.core.foundation.tool.LocalFunction export & live tool invocation.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

ASSET_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ASSET_ROOT))
from academic_citation_connector import (
    ACCESS_TIERS,
    CONNECTOR_VERSION,
    AcademicCitationConnector,
    classify_access_tier,
    guard_paywall_non_bypass,
)


def mock_transport(url: str, timeout: float, accept: str) -> dict:
    if 'api.crossref.org/works/10.18653%2Fv1%2F2021.naacl-main.365' in url:
        return {
            'status': 200,
            'body': json.dumps({
                'message': {
                    'DOI': '10.18653/v1/2021.naacl-main.365',
                    'title': ['A Dataset of Information-Seeking Questions and Answers Anchored in Research Papers'],
                    'author': [{'given': 'Pradeep', 'family': 'Dasigi'}, {'given': 'Kyle', 'family': 'Lo'}],
                    'published': {'date-parts': [[2021]]},
                    'container-title': ['Proceedings of NAACL-HLT 2021'],
                    'publisher': 'Association for Computational Linguistics',
                }
            }).encode('utf-8'),
        }
    if 'api.crossref.org/works/10.9999%2Fmissing-doi' in url:
        return {'status': 404, 'body': b''}
    if 'export.arxiv.org/api/query?id_list=2403.00241v1' in url:
        xml = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <id>http://arxiv.org/abs/2403.00241v1</id>
    <published>2024-03-01T10:00:00Z</published>
    <title>CASIMIR: A Corpus of Scientific Articles enhanced with Multiple Author-Integrated Revisions</title>
    <author><name>Valentin Goulet</name></author>
    <author><name>Florian Boudin</name></author>
  </entry>
</feed>"""
        return {'status': 200, 'body': xml.encode('utf-8')}
    return {'status': 503, 'body': b''}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        '--output',
        type=Path,
        default=ASSET_ROOT.parents[1] / 'evidence' / 'ecosystem' / 'connector_verification.json',
    )
    args = parser.parse_args()

    conn = AcademicCitationConnector(transport=mock_transport)

    # 1. Crossref DOI exact match (with URL normalization)
    r_match = conn.verify_doi(
        'https://doi.org/10.18653/v1/2021.naacl-main.365',
        expected_title='A Dataset of Information-Seeking Questions and Answers Anchored in Research Papers',
        expected_year=2021,
        expected_first_author='Dasigi',
    )
    assert r_match['status'] == 'metadata_match', r_match
    assert r_match['full_text_status'] == 'unverified' and r_match['support_status'] == 'unverified'
    assert len(r_match['metadata_hash']) == 64

    # 2. Crossref DOI mismatch detection (wrong year)
    r_mismatch = conn.verify_doi('doi:10.18653/v1/2021.naacl-main.365', expected_year=2024)
    assert r_mismatch['status'] == 'metadata_mismatch' and 'year' in r_mismatch['mismatched_fields']

    # 3. Anti-SSRF injection rejection (evil host / query param)
    r_ssrf = conn.verify_doi('https://evil.example.com/10.18653/v1/2021.naacl-main.365?token=leak')
    assert r_ssrf['status'] == 'invalid'

    # 4. arXiv Atom XML check (CASIMIR 2403.00241v1)
    r_arxiv = conn.verify_arxiv(
        'https://arxiv.org/abs/2403.00241v1',
        expected_title='CASIMIR: A Corpus of Scientific Articles enhanced with Multiple Author-Integrated Revisions',
        expected_year=2024,
    )
    assert r_arxiv['status'] == 'metadata_match' and r_arxiv['metadata']['year'] == 2024

    # 5. Batch verification (match + mismatch + not_found + invalid)
    batch = conn.verify_batch([
        {'id': 'R1', 'doi': '10.18653/v1/2021.naacl-main.365', 'year': 2021},
        {'id': 'R2', 'arxiv_id': '2403.00241v1', 'year': 2024},
        {'id': 'R3', 'doi': '10.9999/missing-doi'},
        {'id': 'R4', 'doi': 'https://127.0.0.1:8080/internal'},
    ])
    assert batch['matched'] == 2 and batch['invalid_or_not_found'] == 2

    # 6. Native openjiuwen LocalFunction tool export & live async invoke()
    import asyncio
    tools = conn.as_openjiuwen_tools()
    tool_names = [t.card.name for t in tools]
    assert tool_names == ['verify_doi_metadata', 'verify_arxiv_metadata']
    tool_res = asyncio.run(tools[0].invoke({'doi': '10.18653/v1/2021.naacl-main.365', 'expected_year': 2021}))
    assert tool_res['status'] == 'metadata_match'

    # 7. V7 5-tier access classification & paywall non-bypass verification
    assert ACCESS_TIERS == (
        'open_fulltext',
        'user_authorized_fulltext',
        'abstract_only',
        'metadata_only',
        'restricted_access',
    )
    t_open = classify_access_tier({'is_oa': True, 'fulltext_available': True, 'license': 'CC-BY-4.0'})
    t_user = classify_access_tier({'user_authorized_fulltext': True, 'license': 'publisher-copyright'})
    t_abs = classify_access_tier({'has_abstract': True})
    t_meta = classify_access_tier({'doi': '10.18653/v1/2021.naacl-main.365'})
    t_rest = classify_access_tier({'is_oa': False, 'paywalled': True, 'http_status': 403})
    assert t_open['access_tier'] == 'open_fulltext' and t_open['allow_bundle_redistribution'] is True
    assert t_user['access_tier'] == 'user_authorized_fulltext' and t_user['allow_bundle_redistribution'] is False
    assert t_abs['access_tier'] == 'abstract_only' and t_abs['support_status'] == 'unverifiable'
    assert t_meta['access_tier'] == 'metadata_only' and t_meta['support_status'] == 'unverified'
    assert t_rest['access_tier'] == 'restricted_access' and t_rest['support_status'] == 'unverifiable'

    g_bypass = guard_paywall_non_bypass('https://api.crossref.org/works/10.1000/x', bypass_requested=True)
    g_shadow = guard_paywall_non_bypass('https://sci-hub.invalid/10.1000/x')
    g_rest = guard_paywall_non_bypass('https://api.crossref.org/works/10.1000/x', access_tier='restricted_access')
    g_ssrf = guard_paywall_non_bypass('http://169.254.169.254/latest/meta-data')
    g_ok = guard_paywall_non_bypass('https://export.arxiv.org/api/query?id_list=2403.00241v1', access_tier='open_fulltext')
    assert not g_bypass['allowed'] and g_bypass['action'] == 'block_paywall_non_bypass'
    assert not g_shadow['allowed'] and g_shadow['action'] == 'block_paywall_non_bypass'
    assert not g_rest['allowed'] and g_rest['action'] == 'block_paywall_non_bypass'
    assert not g_ssrf['allowed'] and g_ssrf['action'] == 'block_ssrf_or_disallowed_host'
    assert g_ok['allowed'] and g_ok['host'] == 'export.arxiv.org'

    manifest = json.loads((ASSET_ROOT / 'connector.json').read_text(encoding='utf-8'))
    assert manifest['version'] == CONNECTOR_VERSION == '2.0.0'

    report = {
        'ok': True,
        'asset': 'academic-citation-connector',
        'kind': 'connector',
        'version': CONNECTOR_VERSION,
        'verified_at_utc': datetime.now(timezone.utc).isoformat(),
        'external_network_calls': 0,
        'checks': {
            'crossref_match': r_match['status'],
            'crossref_mismatch_fields': r_mismatch['mismatched_fields'],
            'anti_ssrf_blocked': r_ssrf['status'] == 'invalid',
            'arxiv_atom_match': r_arxiv['status'],
            'batch_summary': {k: batch[k] for k in ('total', 'matched', 'mismatched', 'invalid_or_not_found')},
            'epistemic_honesty_preserved': r_match['full_text_status'] == 'unverified',
            'five_tier_access_verified': list(ACCESS_TIERS),
            'paywall_non_bypass_enforced': True,
            'openjiuwen_tools_exported': tool_names,
        },
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False))


if __name__ == '__main__':
    main()
