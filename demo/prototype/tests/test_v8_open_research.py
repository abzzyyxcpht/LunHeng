# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Comprehensive offline unit & integration tests for LunHeng V8 Open Research Data Validation Engine.

Covers:
1. `open_research_provenance.py`: 5 access levels, strict anti-SSRF URL guard, canonical
   DOI / arXiv (with version) / PMCID / OpenAlex parsers, license classification,
   paywall non-bypass guard, and unbreakable `can_verify_fulltext` honesty invariants.
2. `open_research_adapter.py`: Crossref / arXiv / PMC OA (both CC-BY OA XML and strict
   non-OA XML rejection) / OpenAlex (including TLS timeout -> `network_timeout`) /
   UserAuthorizedLocalAdapter, retry with backoff, polite token-bucket rate limiter,
   redirect-disabled transport, SQLite WAL persistent cache, checkpoint/resume, and
   immutable append-only `open_research_audit_log`.
3. Real harvested snapshot `v8_open_research_corpus.json` integrity verification.
4. Independent 16-case V8 Open Research Benchmark (`open_dataset_benchmark.py`) across
   all 8 tasks (2 per task), per-task metrics, receipt reproducibility, zero network calls,
   zero V7 case overlap, and dynamic anti-hardcoding mutation verification.

All tests execute 100% offline with zero live network calls.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from prototype.open_dataset_benchmark import (
    BENCHMARK_SCHEMA,
    CASES_SCHEMA,
    DEFAULT_CASES_PATH,
    DEFAULT_RECEIPT_PATH,
    TASK_TYPES,
    run_v8_open_research_benchmark,
)
from prototype.open_research_adapter import (
    ADAPTER_SCHEMA,
    DEFAULT_SNAPSHOT_PATH,
    OpenResearchCacheStore,
    OpenResearchRouter,
    RedirectBlockedError,
    TokenBucketRateLimiter,
)
from prototype.open_research_provenance import (
    ACCESS_LEVELS,
    ALLOWED_OPEN_RESEARCH_HOSTS,
    PROVENANCE_SCHEMA,
    OpenResearchProvenanceRecord,
    SecurityPolicyError,
    build_provenance_record,
    classify_license,
    guard_paywall_and_login,
    normalize_arxiv_id,
    normalize_doi,
    normalize_openalex_id,
    normalize_pmcid,
    parse_arxiv_id,
    parse_open_research_identifier,
    sha256_canonical_json,
    validate_open_research_url,
    verify_provenance_integrity,
)

DEMO_ROOT = Path(__file__).resolve().parent.parent.parent


class TestOpenResearchProvenance(unittest.TestCase):
    """Tests for V8 provenance schema, SSRF guard, parsers, licenses, and honesty invariants."""

    def test_schema_and_five_access_levels(self) -> None:
        self.assertEqual(PROVENANCE_SCHEMA, 'lunheng.open-research-provenance.v8')
        self.assertEqual(
            set(ACCESS_LEVELS),
            {
                'metadata_only',
                'abstract_only',
                'open_fulltext',
                'user_authorized_fulltext',
                'unavailable_restricted',
            },
        )
        self.assertEqual(
            ALLOWED_OPEN_RESEARCH_HOSTS,
            frozenset({
                'api.openalex.org',
                'api.crossref.org',
                'export.arxiv.org',
                'eutils.ncbi.nlm.nih.gov',
                'www.ncbi.nlm.nih.gov',
                'api.semanticscholar.org',
            }),
        )

    def test_ssrf_url_guard_allows_exact_allowlist_only(self) -> None:
        for host in ALLOWED_OPEN_RESEARCH_HOSTS:
            res = validate_open_research_url(f'https://{host}/works/test')
            self.assertTrue(res['allowed'])
            self.assertEqual(res['host'], host)

        blocked_urls = [
            'http://api.crossref.org/works/10.1038/nature14539',
            'file:///etc/passwd',
            'ftp://export.arxiv.org/api/query',
            'https://127.0.0.1/works',
            'https://169.254.169.254/latest/meta-data/',
            'https://localhost/api',
            'https://[::1]/api',
            'https://10.0.0.1/internal',
            'https://192.168.1.5/admin',
            'https://api.crossref.org:8443/works',
            'https://user:pass@api.crossref.org/works',
            'https://evil.example.com/works',
            'https://api.crossref.org.evil.com/works',
            'https://sci-hub.se/10.1038/nature14539',
            'https://api.crossref.org/works\r\nX-Injected: 1',
            '',
        ]
        for bad in blocked_urls:
            with self.subTest(url=bad):
                with self.assertRaises(SecurityPolicyError):
                    validate_open_research_url(bad)

    def test_canonical_identifier_parsers(self) -> None:
        self.assertEqual(
            normalize_doi('https://doi.org/10.18653/v1/2021.NAACL-main.365.'),
            '10.18653/v1/2021.naacl-main.365',
        )
        self.assertEqual(normalize_doi('doi: 10.1038/nature14539'), '10.1038/nature14539')

        # arXiv preserves version
        parsed_v1 = parse_arxiv_id('arXiv:2105.03011v1')
        self.assertEqual(parsed_v1['canonical_id'], '2105.03011v1')
        self.assertEqual(parsed_v1['base_id'], '2105.03011')
        self.assertEqual(parsed_v1['version'], 'v1')

        parsed_nov = parse_arxiv_id('2004.14974')
        self.assertEqual(parsed_nov['canonical_id'], '2004.14974')
        self.assertIsNone(parsed_nov['version'])
        self.assertEqual(normalize_arxiv_id('https://arxiv.org/abs/2403.00241v2'), '2403.00241v2')
        self.assertEqual(normalize_arxiv_id('cs/0101001v2'), 'cs/0101001v2')

        # PMCID
        self.assertEqual(normalize_pmcid('pmc:13869137'), 'PMC13869137')
        self.assertEqual(
            normalize_pmcid('https://www.ncbi.nlm.nih.gov/pmc/articles/PMC13869155/'),
            'PMC13869155',
        )

        # OpenAlex ID
        self.assertEqual(normalize_openalex_id('w3161820423'), 'W3161820423')
        self.assertEqual(normalize_openalex_id('https://openalex.org/W3161820423'), 'W3161820423')
        self.assertEqual(
            parse_open_research_identifier('https://api.openalex.org/works/W3161820423')['id_type'],
            'openalex',
        )

        # Reject arbitrary URLs & dangerous schemes as identifiers
        for bad_id in ('file:///etc/hosts', 'https://evil.example.com/10.1038/nature14539'):
            with self.assertRaises(SecurityPolicyError):
                parse_open_research_identifier(bad_id)

    def test_license_classifier_all_categories(self) -> None:
        # PLOS ONE CC BY 4.0 wording containing "unrestricted use" MUST be CC BY 4.0 (not restricted!)
        plos = classify_license(
            'This is an open access article distributed under the Creative Commons Attribution License, '
            'which permits unrestricted use, distribution, and reproduction in any medium.',
            license_url='https://creativecommons.org/licenses/by/4.0/',
        )
        self.assertEqual(plos['license'], 'CC BY 4.0')
        self.assertTrue(plos['is_open_license'])
        self.assertTrue(plos['allows_redistribution'])

        cc0 = classify_license(license_url='https://creativecommons.org/publicdomain/zero/1.0/')
        self.assertEqual(cc0['license'], 'CC0')
        self.assertTrue(cc0['is_open_license'])

        cc_sa = classify_license('CC BY-SA 4.0', license_url='https://creativecommons.org/licenses/by-sa/4.0/')
        self.assertEqual(cc_sa['license'], 'CC BY-SA')
        self.assertTrue(cc_sa['is_open_license'])

        arxiv_lic = classify_license(license_url='https://arxiv.org/licenses/nonexclusive-distrib/1.0/')
        self.assertEqual(arxiv_lic['license'], 'arXiv-non-exclusive')
        self.assertFalse(arxiv_lic['allows_redistribution'])

        for restricted_val in (
            'https://www.springer.com/tdm',
            'CC BY-NC-ND 4.0',
            'All rights reserved. Proprietary subscription content.',
        ):
            r = classify_license(restricted_val)
            self.assertEqual(r['license'], 'restricted', msg=restricted_val)
            self.assertFalse(r['is_open_license'])

        unk = classify_license('')
        self.assertEqual(unk['license'], 'unknown')
        self.assertFalse(unk['is_open_license'])

    def test_paywall_guard_and_honest_fulltext_invariants(self) -> None:
        blocked = guard_paywall_and_login(bypass_paywall=True)
        self.assertTrue(blocked['blocked'])
        self.assertEqual(blocked['access_level'], 'unavailable_restricted')
        self.assertFalse(blocked['can_verify_fulltext'])
        self.assertFalse(blocked['paywall_bypass_attempted'])

        # Strictly forbid can_verify_fulltext=True for metadata_only / abstract_only / unavailable_restricted
        for level in ('metadata_only', 'abstract_only', 'unavailable_restricted'):
            rec = build_provenance_record(
                source_provider='crossref',
                source_url='https://api.crossref.org/works/10.1038%2Fnature14539',
                identifier_type='doi',
                canonical_id='10.1038/nature14539',
                access_level=level,
                content_payload='{}',
                has_fulltext=True,  # even if caller passes True, invariant keeps it False!
            )
            self.assertFalse(rec.can_verify_fulltext)
            self.assertTrue(verify_provenance_integrity(rec)['valid'])

            with self.assertRaises(ValueError):
                OpenResearchProvenanceRecord(
                    source_provider='crossref',
                    source_url='https://api.crossref.org/works/10.1038%2Fnature14539',
                    identifier_type='doi',
                    canonical_id='10.1038/nature14539',
                    access_level=level,
                    license='restricted',
                    content_sha256='a' * 64,
                    trust_tier='tier4_metadata_only',
                    fetched_at_utc='2026-12-17T00:00:00+00:00',
                    can_verify_fulltext=True,
                )

        # Claiming open_fulltext with a restricted license automatically downgrades!
        downgraded = build_provenance_record(
            source_provider='pmc_oa',
            source_url='https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pmc&id=12345&retmode=xml',
            identifier_type='pmcid',
            canonical_id='PMC12345',
            access_level='open_fulltext',
            license_text='All rights reserved',
            content_payload='<article/>',
            has_fulltext=True,
        )
        self.assertEqual(downgraded.access_level, 'unavailable_restricted')
        self.assertFalse(downgraded.can_verify_fulltext)


class TestOpenResearchAdaptersAndResilience(unittest.TestCase):
    """Tests adapter parsing, PMC OA XML license gate, timeout handling, retry, rate-limit, and redirect block."""

    def test_pmc_oa_xml_license_gate_distinguishes_oa_vs_non_oa(self) -> None:
        oa_xml = b"""<?xml version="1.0" encoding="UTF-8"?>
        <pmc-articleset><article>
          <front><article-meta>
            <article-id pub-id-type="doi">10.1371/journal.pone.0999999</article-id>
            <title-group><article-title>Open Access Clinical Trial</article-title></title-group>
            <permissions>
              <license xlink:href="https://creativecommons.org/licenses/by/4.0/" xmlns:xlink="http://www.w3.org/1999/xlink">
                <license-p>This article is distributed under CC BY 4.0 permitting unrestricted use.</license-p>
              </license>
            </permissions>
            <abstract><p>Abstract summary of trial outcomes.</p></abstract>
          </article-meta></front>
          <body><sec id="sec1"><title>Results</title>
            <p>Across 240 randomized patients across four hospital centers, the primary endpoint was met with p = 0.004 and sustained 12-month improvement in functional recovery scores.</p>
          </sec></body>
        </article></pmc-articleset>"""

        non_oa_xml_with_comment = b"""<?xml version="1.0" encoding="UTF-8"?>
        <pmc-articleset><article>
          <!--The publisher of this article does not allow downloading of the full text in XML form.-->
          <front><article-meta>
            <title-group><article-title>Restricted Publisher Article</article-title></title-group>
            <permissions><copyright-statement>Copyright 2025 Publisher. All rights reserved.</copyright-statement></permissions>
            <abstract><p>Only the abstract is visible in PMC XML.</p></abstract>
          </article-meta></front>
        </article></pmc-articleset>"""

        non_oa_xml_with_body_no_open_license = b"""<?xml version="1.0" encoding="UTF-8"?>
        <pmc-articleset><article>
          <front><article-meta>
            <title-group><article-title>Proprietary XML With Body</article-title></title-group>
            <permissions><copyright-statement>All rights reserved.</copyright-statement></permissions>
            <abstract><p>Summary text.</p></abstract>
          </article-meta></front>
          <body><sec id="s1"><title>Results</title>
            <p>Proprietary body text that must NEVER be treated as open_fulltext when license is restricted or missing open terms in JATS XML.</p>
          </sec></body>
        </article></pmc-articleset>"""

        def fake_transport(url: str, *, timeout_s: float = 5.0, headers=None):
            if 'esummary' in url:
                return {'status': 200, 'body': b'{"result": {}}', 'headers': {}}
            if 'id=111111' in url:
                return {'status': 200, 'body': oa_xml, 'headers': {}}
            if 'id=222222' in url:
                return {'status': 200, 'body': non_oa_xml_with_comment, 'headers': {}}
            return {'status': 200, 'body': non_oa_xml_with_body_no_open_license, 'headers': {}}

        with tempfile.TemporaryDirectory() as tmp:
            router = OpenResearchRouter(
                cache_db_path=Path(tmp) / 'cache.sqlite3',
                transport=fake_transport,
                sleep_fn=lambda _: None,
            )
            rec_oa = router.fetch_record('PMC111111', provider='pmc_oa', allow_network=True)
            self.assertEqual(rec_oa['access_level'], 'open_fulltext')
            self.assertTrue(rec_oa['can_verify_fulltext'])
            self.assertEqual(rec_oa['provenance']['license'], 'CC BY 4.0')
            self.assertEqual(len(rec_oa['fulltext_sections']), 1)

            rec_comment = router.fetch_record('PMC222222', provider='pmc_oa', allow_network=True)
            self.assertEqual(rec_comment['access_level'], 'abstract_only')
            self.assertFalse(rec_comment['can_verify_fulltext'])
            self.assertEqual(rec_comment['fulltext_sections'], [])
            self.assertEqual(rec_comment['fulltext_excerpt'], '')

            rec_restricted_body = router.fetch_record('PMC333333', provider='pmc_oa', allow_network=True)
            self.assertNotEqual(rec_restricted_body['access_level'], 'open_fulltext')
            self.assertFalse(rec_restricted_body['can_verify_fulltext'])
            self.assertEqual(rec_restricted_body['fulltext_sections'], [])
            self.assertEqual(rec_restricted_body['fulltext_excerpt'], '')

    def test_openalex_timeout_and_retry_backoff_and_rate_limiter(self) -> None:
        # 1. OpenAlex TLS timeout -> fetch_status='network_timeout'
        def timeout_transport(url: str, *, timeout_s: float = 5.0, headers=None):
            raise TimeoutError('The handshake operation timed out')

        with tempfile.TemporaryDirectory() as tmp:
            router = OpenResearchRouter(
                cache_db_path=Path(tmp) / 'oa.sqlite3',
                transport=timeout_transport,
                max_retries=1,
                sleep_fn=lambda _: None,
            )
            rec = router.fetch_record('W3161820423', provider='openalex', allow_network=True)
            self.assertEqual(rec['fetch_status'], 'network_timeout')
            self.assertEqual(rec['access_level'], 'unavailable_restricted')
            self.assertFalse(rec['can_verify_fulltext'])
            self.assertEqual(rec['extra']['attempts'], 2)

        # 2. Retry with backoff on 429 -> 503 -> 200
        call_count = {'n': 0}
        recorded_sleeps: list[float] = []

        def flaky_crossref(url: str, *, timeout_s: float = 5.0, headers=None):
            call_count['n'] += 1
            if call_count['n'] == 1:
                return {'status': 429, 'body': b'', 'headers': {'Retry-After': '1'}}
            if call_count['n'] == 2:
                return {'status': 503, 'body': b'', 'headers': {}}
            return {
                'status': 200,
                'body': json.dumps({
                    'message': {
                        'DOI': '10.18653/v1/2021.naacl-main.365',
                        'title': ['QASPER Test'],
                        'author': [{'given': 'Pradeep', 'family': 'Dasigi'}],
                        'published': {'date-parts': [[2021, 6]]},
                    }
                }).encode('utf-8'),
                'headers': {},
            }

        with tempfile.TemporaryDirectory() as tmp:
            router = OpenResearchRouter(
                cache_db_path=Path(tmp) / 'retry.sqlite3',
                transport=flaky_crossref,
                max_retries=2,
                backoff_base_s=0.25,
                sleep_fn=recorded_sleeps.append,
                rate_limiter=TokenBucketRateLimiter(default_rate_per_sec=100.0, default_burst=10.0, sleep_fn=lambda _: None),
            )
            rec = router.fetch_record('10.18653/v1/2021.naacl-main.365', provider='crossref', allow_network=True)
            self.assertEqual(rec['fetch_status'], 'ok')
            self.assertEqual(call_count['n'], 3)
            self.assertEqual(rec['extra']['attempts'], 3)
            self.assertEqual(recorded_sleeps, [1.0, 0.5])

        # 3. TokenBucketRateLimiter throttling with deterministic virtual clock
        now = {'t': 100.0}
        slept: list[float] = []

        def fake_sleep(dt: float) -> None:
            slept.append(round(dt, 4))
            now['t'] += dt

        limiter = TokenBucketRateLimiter(
            per_host_rates={'export.arxiv.org': (0.5, 1.0)},
            clock=lambda: now['t'],
            sleep_fn=fake_sleep,
        )
        self.assertEqual(limiter.acquire('export.arxiv.org'), 0.0)
        wait_s = limiter.acquire('export.arxiv.org')
        self.assertAlmostEqual(wait_s, 2.0, places=3)
        self.assertEqual(slept, [2.0])

    def test_redirect_blocked_and_offline_default_zero_egress(self) -> None:
        calls = {'n': 0}

        def redirect_transport(url: str, *, timeout_s: float = 5.0, headers=None):
            calls['n'] += 1
            return {'status': 302, 'body': b'', 'headers': {'Location': 'http://169.254.169.254/latest/meta-data/'}}

        with tempfile.TemporaryDirectory() as tmp:
            router = OpenResearchRouter(
                cache_db_path=Path(tmp) / 'sec.sqlite3',
                transport=redirect_transport,
                sleep_fn=lambda _: None,
            )
            # Default allow_network=False makes ZERO calls
            miss = router.fetch_record('10.18653/v1/2021.naacl-main.365', provider='crossref')
            self.assertEqual(miss['fetch_status'], 'offline_cache_miss')
            self.assertEqual(calls['n'], 0)
            self.assertFalse(miss['can_verify_fulltext'])

            # Live redirect response raises RedirectBlockedError
            with self.assertRaises(RedirectBlockedError):
                router.fetch_record('10.18653/v1/2021.naacl-main.365', provider='crossref', allow_network=True)
            self.assertEqual(calls['n'], 1)

            # Paywall bypass attempt is blocked without calling transport
            blocked = router.fetch_record(
                '10.1038/nature14539',
                provider='crossref',
                allow_network=True,
                user_authorized_context={'bypass_paywall': True},
            )
            self.assertEqual(blocked['fetch_status'], 'security_blocked')
            self.assertEqual(blocked['access_level'], 'unavailable_restricted')
            self.assertEqual(calls['n'], 1)

    def test_user_authorized_local_adapter_bundled_and_local_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            router = OpenResearchRouter(cache_db_path=tmp_path / 'local.sqlite3')

            # Bundled CC BY 4.0 QASPER archive
            qasper = router.fetch_record('2105.03011v1', provider='local_authorized', allow_network=False)
            self.assertEqual(qasper['fetch_status'], 'local_loaded')
            self.assertEqual(qasper['access_level'], 'open_fulltext')
            self.assertTrue(qasper['can_verify_fulltext'])
            self.assertTrue(qasper['extra']['manifest_sha256_verified'])

            # User-authorized local JSON file
            user_doc = tmp_path / 'private_study.json'
            user_doc.write_text(
                json.dumps({
                    'title': 'Private Cohort Study',
                    'authors': ['Alice Zhang'],
                    'year': 2026,
                    'license': 'restricted',
                    'full_text': 'Methods: 120 patients were randomized. Results: primary endpoint improved by 14.2%.',
                }),
                encoding='utf-8',
            )
            loaded = router.fetch_record(
                'local-private-1',
                provider='local_authorized',
                user_authorized_context={'file_path': str(user_doc), 'user_authorized': True},
            )
            self.assertEqual(loaded['access_level'], 'user_authorized_fulltext')
            self.assertTrue(loaded['can_verify_fulltext'])
            self.assertFalse(loaded['provenance']['redistribution_allowed'])

            # Without explicit user_authorized=True -> rejected
            rejected = router.fetch_record(
                'local-private-2',
                provider='local_authorized',
                user_authorized_context={'file_path': str(user_doc), 'user_authorized': False},
            )
            self.assertEqual(rejected['access_level'], 'unavailable_restricted')
            self.assertFalse(rejected['can_verify_fulltext'])

    def test_crossref_arxiv_openalex_parsing_and_fallback_order(self) -> None:
        def multi_transport(url: str, *, timeout_s: float = 5.0, headers=None):
            if 'api.crossref.org' in url and 'notfound' in url:
                return {'status': 404, 'body': b'Resource not found.', 'headers': {}}
            if 'api.crossref.org' in url:
                return {
                    'status': 200,
                    'body': json.dumps({
                        'message': {
                            'DOI': '10.1234/demo.abs',
                            'title': ['Demo Abstract Paper'],
                            'author': [{'given': 'Jane', 'family': 'Doe'}],
                            'published': {'date-parts': [[2025, 4]]},
                            'abstract': '<jats:p>Structured JATS abstract text.</jats:p>',
                        }
                    }).encode('utf-8'),
                    'headers': {},
                }
            if 'api.openalex.org' in url:
                return {
                    'status': 200,
                    'body': json.dumps({
                        'id': 'https://openalex.org/W9999999999',
                        'doi': 'https://doi.org/10.1234/notfound.fallback',
                        'title': 'Fallback OpenAlex Record',
                        'publication_year': 2024,
                        'authorships': [{'author': {'display_name': 'Jane Doe'}}],
                        'primary_location': {'license': 'cc-by', 'source': {'display_name': 'Open Journal'}},
                        'abstract_inverted_index': {'Fallback': [0], 'reconstructed': [1], 'abstract.': [2]},
                    }).encode('utf-8'),
                    'headers': {},
                }
            if 'export.arxiv.org' in url and '9999.99999' in url:
                return {'status': 200, 'body': b'<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom"></feed>', 'headers': {}}
            return {'status': 404, 'body': b'', 'headers': {}}

        with tempfile.TemporaryDirectory() as tmp:
            router = OpenResearchRouter(
                cache_db_path=Path(tmp) / 'multi.sqlite3',
                transport=multi_transport,
                sleep_fn=lambda _: None,
                rate_limiter=TokenBucketRateLimiter(default_rate_per_sec=100.0, default_burst=10.0, sleep_fn=lambda _: None),
            )
            # Crossref with JATS abstract -> abstract_only, can_verify_fulltext=False
            cr = router.fetch_record('10.1234/demo.abs', provider='crossref', allow_network=True)
            self.assertEqual(cr['access_level'], 'abstract_only')
            self.assertFalse(cr['can_verify_fulltext'])
            self.assertEqual(cr['abstract'], 'Structured JATS abstract text.')

            # Fallback from Crossref 404 -> OpenAlex 200 with abstract_inverted_index reconstruction
            fb = router.fetch_record(
                '10.1234/notfound.fallback',
                allow_network=True,
                fallback_order=['crossref', 'openalex'],
            )
            self.assertEqual(fb['provider'], 'openalex')
            self.assertEqual(fb['fetch_status'], 'ok')
            self.assertEqual(fb['access_level'], 'abstract_only')
            self.assertFalse(fb['can_verify_fulltext'])
            self.assertEqual(fb['abstract'], 'Fallback reconstructed abstract.')
            self.assertEqual(fb['provenance']['license'], 'CC BY 4.0')

            # arXiv empty feed -> not_found
            nf = router.fetch_record('9999.99999v1', provider='arxiv', allow_network=True)
            self.assertEqual(nf['fetch_status'], 'not_found')
            self.assertEqual(nf['access_level'], 'unavailable_restricted')
            self.assertFalse(nf['can_verify_fulltext'])


class TestSQLiteCacheCheckpointAndImmutableAuditLog(unittest.TestCase):
    """Tests SQLite WAL cache persistence, batch checkpoint/resume, and append-only audit immutability."""

    def test_wal_cache_checkpoint_resume_and_immutable_audit_log(self) -> None:
        calls = {'n': 0}

        def fake_arxiv(url: str, *, timeout_s: float = 5.0, headers=None):
            calls['n'] += 1
            aid = '2105.03011v1' if '2105.03011' in url else '2403.00241v2'
            xml = f"""<?xml version="1.0" encoding="UTF-8"?>
            <feed xmlns="http://www.w3.org/2005/Atom">
              <entry>
                <id>http://arxiv.org/abs/{aid}</id>
                <published>2024-03-01T00:00:00Z</published>
                <updated>2024-03-19T00:00:00Z</updated>
                <title>Sample {aid}</title>
                <summary>Abstract text for {aid}.</summary>
                <author><name>Test Author</name></author>
              </entry>
            </feed>""".encode('utf-8')
            return {'status': 200, 'body': xml, 'headers': {}}

        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / 'v8_cache.sqlite3'
            router = OpenResearchRouter(
                cache_db_path=db_path,
                transport=fake_arxiv,
                sleep_fn=lambda _: None,
                rate_limiter=TokenBucketRateLimiter(default_rate_per_sec=100.0, default_burst=10.0, sleep_fn=lambda _: None),
            )

            # Verify WAL journal mode
            conn = sqlite3.connect(str(db_path))
            try:
                mode = conn.execute('PRAGMA journal_mode;').fetchone()[0]
                self.assertEqual(str(mode).lower(), 'wal')
            finally:
                conn.close()

            items = [
                {'item_key': 'k1', 'provider': 'arxiv', 'identifier': '2105.03011v1'},
                {'item_key': 'k2', 'provider': 'arxiv', 'identifier': '2403.00241v2'},
            ]
            run1 = router.harvest_batch(items, job_id='job-v8-1', allow_network=True, resume=True)
            self.assertEqual(run1['executed_count'], 2)
            self.assertEqual(run1['resumed_from_checkpoint_count'], 0)
            self.assertEqual(calls['n'], 2)

            # Second run with resume=True skips all completed checkpoints (0 network calls!)
            run2 = router.harvest_batch(items, job_id='job-v8-1', allow_network=True, resume=True)
            self.assertEqual(run2['executed_count'], 0)
            self.assertEqual(run2['resumed_from_checkpoint_count'], 2)
            self.assertEqual(calls['n'], 2)

            # Cache hit on direct offline fetch
            cached_rec = router.fetch_record('2105.03011v1', provider='arxiv', allow_network=False)
            self.assertTrue(cached_rec['cache_hit'])
            self.assertEqual(calls['n'], 2)

            # Audit log hash chain integrity
            audit_rows = router.list_audit_log(limit=50)
            self.assertGreaterEqual(len(audit_rows), 3)
            chain = router.store.verify_audit_chain()
            self.assertTrue(chain['valid'])

            # Audit log immutability triggers forbid UPDATE and DELETE!
            conn = sqlite3.connect(str(db_path))
            try:
                with self.assertRaises(sqlite3.DatabaseError):
                    conn.execute("UPDATE open_research_audit_log SET fetch_status = 'tampered' WHERE id = 1")
                with self.assertRaises(sqlite3.DatabaseError):
                    conn.execute("DELETE FROM open_research_audit_log WHERE id = 1")
            finally:
                conn.close()


class TestHarvestedOpenResearchSnapshot(unittest.TestCase):
    """Verifies integrity and honesty of the real live-harvested V8 corpus snapshot."""

    def test_harvested_corpus_integrity_and_provenance(self) -> None:
        self.assertTrue(DEFAULT_SNAPSHOT_PATH.is_file(), 'Harvested snapshot must exist')
        snap = json.loads(DEFAULT_SNAPSHOT_PATH.read_text(encoding='utf-8'))
        self.assertEqual(snap['schema'], 'lunheng.open-research-corpus.v8')
        records = snap['records']
        self.assertGreaterEqual(len(records), 15)
        self.assertEqual(snap['snapshot_sha256'], sha256_canonical_json(records))

        providers = {r['provider'] for r in records}
        self.assertTrue({'crossref', 'arxiv', 'pmc_oa', 'local_authorized', 'openalex'}.issubset(providers))

        # Every single record must pass provenance honesty invariants
        for rec in records:
            prov = rec['provenance']
            check = verify_provenance_integrity(prov)
            self.assertTrue(check['valid'], msg=f"{rec['canonical_id']}: {check['issues']}")
            if rec['provider'] in ('crossref', 'arxiv', 'pmc_oa', 'openalex'):
                self.assertTrue(validate_open_research_url(prov['source_url'])['allowed'])

        # Real non-OA Nature DOI must be metadata_only with can_verify_fulltext=False
        nature = next(r for r in records if r['canonical_id'] == '10.1038/nature14539')
        self.assertEqual(nature['access_level'], 'metadata_only')
        self.assertFalse(nature['can_verify_fulltext'])
        self.assertEqual(nature['provenance']['license'], 'restricted')

        # Real PMC OA CC BY 4.0 papers must have verified open_fulltext & real sections
        pmc_recs = [r for r in records if r['provider'] == 'pmc_oa']
        self.assertGreaterEqual(len(pmc_recs), 2)
        for pmc in pmc_recs:
            self.assertEqual(pmc['access_level'], 'open_fulltext')
            self.assertTrue(pmc['can_verify_fulltext'])
            self.assertEqual(pmc['provenance']['license'], 'CC BY 4.0')
            self.assertGreaterEqual(len(pmc['fulltext_sections']), 3)


class TestV8OpenResearchBenchmark(unittest.TestCase):
    """Verifies the independent 16-case V8 benchmark, per-task metrics, receipt, and anti-hardcoding."""

    def test_16_cases_independent_from_v7_and_2_per_task(self) -> None:
        cases_doc = json.loads(DEFAULT_CASES_PATH.read_text(encoding='utf-8'))
        self.assertEqual(cases_doc['schema'], CASES_SCHEMA)
        cases = cases_doc['cases']
        self.assertEqual(len(cases), 16)

        by_task: dict[str, int] = {}
        v8_ids: set[str] = set()
        for c in cases:
            cid = c['case_id']
            self.assertNotIn(cid, v8_ids)
            v8_ids.add(cid)
            t = c['task_type']
            by_task[t] = by_task.get(t, 0) + 1

        self.assertEqual(set(by_task.keys()), set(TASK_TYPES))
        for t in TASK_TYPES:
            self.assertEqual(by_task[t], 2, msg=f'Task {t} must have exactly 2 cases')

        # Strictly disjoint from V6/V7's 39 frozen cases
        v7_ids: set[str] = set()
        for rel in (
            'evidence/benchmark/v6_frozen_cases.json',
            'evidence/benchmark/v7_cross_paper_cases.json',
            'evidence/benchmark/v7_multimodal_cases.json',
        ):
            p = DEMO_ROOT / rel
            if p.is_file():
                d = json.loads(p.read_text(encoding='utf-8'))
                items = d.get('cases', d) if isinstance(d, dict) else d
                for item in items:
                    v7_ids.add(str(item.get('case_id') or item.get('id')))
        self.assertEqual(len(v7_ids), 39)
        self.assertTrue(v8_ids.isdisjoint(v7_ids))

    def test_benchmark_runs_offline_matches_receipt_and_reports_per_task_metrics(self) -> None:
        receipt = run_v8_open_research_benchmark()
        self.assertEqual(receipt['schema'], BENCHMARK_SCHEMA)
        self.assertEqual(receipt['external_network_calls'], 0)
        self.assertEqual(receipt['overall_summary']['total_cases'], 16)
        self.assertEqual(receipt['overall_summary']['passed_cases'], 16)
        self.assertTrue(receipt['overall_summary']['all_passed'])
        self.assertIn('min_task_f1', receipt['overall_summary'])
        self.assertIn('weakest_tasks', receipt['overall_summary'])
        self.assertIn('dataset_version', receipt)
        self.assertIn('annotation_rules', receipt)
        self.assertIn('failure_cases', receipt)
        self.assertIn('sample_size_and_limitations', receipt)

        required_metric_keys = {
            'precision',
            'recall',
            'f1',
            'fpr',
            'unverifiable_rate',
            'human_review_rate',
            'evidence_localization_accuracy',
        }
        for t in TASK_TYPES:
            self.assertIn(t, receipt['per_task_metrics'])
            m = receipt['per_task_metrics'][t]
            self.assertTrue(required_metric_keys.issubset(m.keys()))
            self.assertEqual(m['counts']['total_cases'], 2)
            self.assertEqual(m['evidence_localization_accuracy'], 1.0)

        # Verify persisted receipt matches live deterministic computation
        self.assertTrue(DEFAULT_RECEIPT_PATH.is_file())
        saved = json.loads(DEFAULT_RECEIPT_PATH.read_text(encoding='utf-8'))
        self.assertEqual(saved['receipt_sha256'], receipt['receipt_sha256'])
        self.assertEqual(saved['corpus_snapshot_sha256'], receipt['corpus_snapshot_sha256'])

    def test_dynamic_mutation_proves_zero_case_id_hardcoding(self) -> None:
        cases_doc = json.loads(DEFAULT_CASES_PATH.read_text(encoding='utf-8'))
        mutated_doc = copy.deepcopy(cases_doc)
        # Mutate case 0 (clean citation match) into a wrong-year citation under a brand-new unseen case_id
        c0 = mutated_doc['cases'][0]
        c0['case_id'] = 'UNSEEN-MUTATION-999'
        c0['input']['supplied_citation']['year'] = 2018  # real QASPER year is 2021
        c0['expected']['verdict'] = 'metadata_mismatch'
        c0['expected']['issue_detected'] = True
        c0['expected']['expected_mismatched_fields'] = ['year']

        with tempfile.TemporaryDirectory() as tmp:
            mut_path = Path(tmp) / 'mutated_cases.json'
            mut_path.write_text(json.dumps(mutated_doc, ensure_ascii=False), encoding='utf-8')
            res = run_v8_open_research_benchmark(cases_path=mut_path)
            r0 = res['case_results'][0]
            self.assertEqual(r0['case_id'], 'UNSEEN-MUTATION-999')
            self.assertEqual(r0['actual']['verdict'], 'metadata_mismatch')
            self.assertEqual(r0['details']['mismatched_fields'], ['year'])
            self.assertTrue(r0['passed'])

    def test_dynamic_mutation_subgroup_sum_and_unverifiable_gate(self) -> None:
        cases_doc = json.loads(DEFAULT_CASES_PATH.read_text(encoding='utf-8'))
        mutated_doc = copy.deepcopy(cases_doc)
        # Mutate case 4 (clean method_result_consistency) so subgroup counts sum to 139 != N=149
        c4 = mutated_doc['cases'][4]
        c4['case_id'] = 'UNSEEN-SUM-CHECK-888'
        c4['input']['methods_text'] = c4['input']['methods_text'].replace('Manhattan (n = 66)', 'Manhattan (n = 56)')
        c4['expected']['verdict'] = 'inconsistent'
        c4['expected']['issue_detected'] = True
        c4['expected']['expected_localization_anchor'] = '149'

        # Mutate case 2 (claim_evidence_support) to point to non-OA metadata_only DOI -> must become unverifiable
        c2 = mutated_doc['cases'][2]
        c2['case_id'] = 'UNSEEN-GATE-CHECK-777'
        c2['input']['identifier'] = '10.1038/nature14539'
        c2['input']['provider'] = 'crossref'
        c2['expected']['verdict'] = 'unverifiable'
        c2['expected']['issue_detected'] = True
        c2['expected']['unverifiable'] = True
        c2['expected']['human_review_required'] = True
        c2['expected']['expected_localization_anchor'] = 'metadata_only'

        with tempfile.TemporaryDirectory() as tmp:
            mut_path = Path(tmp) / 'mutated2.json'
            mut_path.write_text(json.dumps(mutated_doc, ensure_ascii=False), encoding='utf-8')
            res = run_v8_open_research_benchmark(cases_path=mut_path)
            self.assertEqual(res['case_results'][4]['actual']['verdict'], 'inconsistent')
            self.assertTrue(res['case_results'][4]['passed'])
            self.assertEqual(res['case_results'][2]['actual']['verdict'], 'unverifiable')
            self.assertTrue(res['case_results'][2]['actual']['human_review_required'])
            self.assertTrue(res['case_results'][2]['passed'])


if __name__ == '__main__':
    unittest.main()
