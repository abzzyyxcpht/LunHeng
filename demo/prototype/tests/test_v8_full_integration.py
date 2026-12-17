# Copyright (c) 2026 LunHeng. Apache-2.0.
"""End-to-end HTTP, CLI, Security, and V7-Parity integration tests for LunHeng V8 Round 1."""
from __future__ import annotations

import base64
import io
import json
from pathlib import Path
import sys
import tempfile
from threading import Thread
import unittest
from contextlib import redirect_stdout, redirect_stderr
from urllib.error import HTTPError
from urllib.request import Request, urlopen

DEMO_ROOT = Path(__file__).resolve().parents[2]
if str(DEMO_ROOT) not in sys.path:
    sys.path.insert(0, str(DEMO_ROOT))

from prototype import cli as lh_cli
from prototype.server import create_server


def _http(base_url: str, method: str, path: str, payload: dict | None = None, timeout: int = 90) -> tuple[int, dict]:
    data = json.dumps(payload, ensure_ascii=False).encode('utf-8') if payload is not None else None
    headers = {'Content-Type': 'application/json'} if data is not None else {}
    req = Request(f'{base_url}{path}', data=data, headers=headers, method=method)
    try:
        with urlopen(req, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read().decode('utf-8'))
    except HTTPError as err:
        raw = err.read().decode('utf-8', errors='replace')
        try:
            body = json.loads(raw)
        except Exception:
            body = {'raw': raw[:200]}
        return err.code, body


class V8FullIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix='lh_v8_int_')
        db_path = Path(cls._tmp.name) / 'sessions.sqlite3'
        cls.server = create_server(0, 'offline-rules', host='127.0.0.1', db_path=db_path)
        cls.thread = Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f'http://127.0.0.1:{cls.server.server_port}'

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=5)
        cls._tmp.cleanup()

    def test_01_static_assets_and_v8_ui_registration(self) -> None:
        for asset in ('index.html', 'v8_research_engine.js', 'v8_research_engine.css', 'app.js'):
            with urlopen(f'{self.base}/{asset}', timeout=15) as resp:
                self.assertEqual(resp.status, 200)
                text = resp.read().decode('utf-8')
                self.assertGreater(len(text), 200)
                if asset == 'index.html':
                    self.assertIn('research-v8-tab', text)
                    self.assertIn('v8_research_engine.js', text)
                    self.assertIn('v8_research_engine.css', text)
                if asset == 'app.js':
                    self.assertIn("'research-v8'", text)

    def test_02_open_research_provenance_offline_fetch_and_ssrf_block(self) -> None:
        st, prov = _http(self.base, 'GET', '/api/v8/open-research/provenance')
        self.assertEqual(st, 200)
        self.assertEqual(prov['schema'], 'lunheng.open-research-provenance-view.v8')
        self.assertGreaterEqual(prov['corpus_summary']['total_records'], 18)
        self.assertTrue(prov['audit_log']['hash_chain_valid'])
        self.assertFalse(prov['security_policy']['default_allow_network'])

        # Offline fetch of real harvested Nature metadata-only record
        st, res = _http(self.base, 'POST', '/api/v8/open-research/fetch', {
            'identifier': '10.1038/nature14539',
            'allow_network': False,
        })
        self.assertEqual(st, 200)
        self.assertEqual(res['provenance']['access_level'], 'metadata_only')
        self.assertFalse(res['provenance']['can_verify_fulltext'])
        self.assertTrue(res['audit_chain']['valid'])

        # Offline fetch of real harvested PMC OA CC BY 4.0 fulltext
        st, pmc = _http(self.base, 'POST', '/api/v8/open-research/fetch', {
            'identifier': 'PMC13872866',
            'allow_network': False,
        })
        self.assertEqual(st, 200)
        self.assertEqual(pmc['provenance']['access_level'], 'open_fulltext')
        self.assertTrue(pmc['provenance']['can_verify_fulltext'])

        # SSRF attempt to localhost / metadata IP MUST return 403
        for bad_url in ('http://127.0.0.1/admin', 'http://169.254.169.254/latest/meta-data/'):
            st, blocked = _http(self.base, 'POST', '/api/v8/open-research/fetch', {
                'identifier': bad_url,
                'allow_network': False,
            })
            self.assertEqual(st, 403)
            self.assertIn('error', blocked)

        # Paywall bypass flag MUST be blocked and logged
        st, pw = _http(self.base, 'POST', '/api/v8/open-research/fetch', {
            'identifier': '10.1038/nature14539',
            'allow_network': False,
            'user_authorized_context': {'bypass_paywall': True},
        })
        self.assertEqual(st, 200)
        self.assertEqual(pw['record']['fetch_status'], 'security_blocked')
        self.assertFalse(pw['provenance']['can_verify_fulltext'])

    def test_03_multimodal_v2_fixtures_portable_stdlib_and_path_traversal_guard(self) -> None:
        st, fix = _http(self.base, 'GET', '/api/v8/figures/v2/fixtures')
        self.assertEqual(st, 200)
        self.assertGreaterEqual(len(fix['fixtures']), 12)
        self.assertEqual(len(fix['chart_types_supported']), 11)
        self.assertEqual(len(fix['provenance_tiers']), 5)

        # Analyze bundled forest-plot / joint reasoning scenario
        st, res = _http(self.base, 'POST', '/api/v8/figures/v2/analyze', {'case_id': 'MMV2-03'})
        self.assertEqual(st, 200)
        self.assertEqual(res['schema'], 'lunheng.multimodal-figures.v8')
        self.assertTrue(res['provenance_invariant_audit']['passed'])
        self.assertGreaterEqual(res['figures_count'], 1)

        # Analyze portable PNG under forced pure-stdlib mode
        st, png_res = _http(self.base, 'POST', '/api/v8/figures/v2/analyze', {
            'fixture_filename': 'fig_v8_portable_bar.png',
            'force_portable_stdlib': True,
        })
        self.assertEqual(st, 200)
        fig = png_res['figures'][0]
        self.assertEqual(fig['runtime_mode'], 'portable_stdlib_lightweight')
        self.assertTrue(png_res['provenance_invariant_audit']['passed'])
        for pt in fig.get('data_points') or []:
            self.assertFalse(pt.get('is_raw_experimental_data', False))

        # Base64 upload path works cleanly
        png_bytes = (DEMO_ROOT / 'prototype' / 'data' / 'v8_figures' / 'fig_v8_portable_bar.png').read_bytes()
        st, up = _http(self.base, 'POST', '/api/v8/figures/v2/analyze', {
            'image_base64': base64.b64encode(png_bytes).decode('ascii'),
            'filename': 'uploaded_bar.png',
            'force_portable_stdlib': True,
        })
        self.assertEqual(st, 200)
        self.assertEqual(up['source_mode'], 'uploaded_base64')
        self.assertTrue(up['provenance_invariant_audit']['passed'])

        # Path traversal MUST be rejected (400)
        st, bad = _http(self.base, 'POST', '/api/v8/figures/v2/analyze', {
            'fixture_filename': '../../server.py',
        })
        self.assertEqual(st, 400)

    def test_04_evidence_network_v2_progressive_query_and_honesty_invariants(self) -> None:
        # Full 8-layer network with pagination
        st, net = _http(self.base, 'POST', '/api/v8/evidence-network/v2', {
            'case_id': 'V8-CPN-14',
            'offset': 0,
            'limit': 12,
        })
        self.assertEqual(st, 200)
        self.assertEqual(net['schema'], 'lunheng.cross-paper-network.v8')
        q = net['query_result']
        self.assertLessEqual(len(q['nodes']), 12)
        self.assertGreater(q['total_nodes'], 0)

        # Expand clicked node neighborhood
        first_node_id = q['nodes'][0]['node_id']
        st, exp = _http(self.base, 'POST', '/api/v8/evidence-network/v2', {
            'case_id': 'V8-CPN-14',
            'expand_node_id': first_node_id,
            'limit': 30,
        })
        self.assertEqual(st, 200)
        self.assertIsNotNone(exp['query_result'].get('expanded_neighborhood'))
        self.assertEqual(exp['query_result']['expanded_neighborhood']['center_node']['node_id'], first_node_id)

        # Author-only overlap MUST report independence_unconfirmed (never false non_independent)
        st, indep_net = _http(self.base, 'POST', '/api/v8/evidence-network/v2', {
            'case_id': 'V8-CPN-07',
        })
        self.assertEqual(st, 200)
        verdicts = [p['verdict'] for p in (indep_net['independence_analysis'].get('pair_audit_trail') or [])]
        self.assertIn('independence_unconfirmed', verdicts)
        self.assertNotIn('non_independent', verdicts)

    def test_05_v8_benchmarks_overview_and_live_offline_run_separate_from_v7(self) -> None:
        st, ov = _http(self.base, 'GET', '/api/v8/benchmarks/overview')
        self.assertEqual(st, 200)
        self.assertTrue(ov['strictly_separate_from_v7_39_cases'])
        self.assertEqual(ov['v7_frozen_baseline_cases'], 39)
        self.assertEqual(ov['v8_independent_cases_total'], 44)
        self.assertEqual(ov['v8_independent_cases_passed'], 44)

        st, run = _http(self.base, 'POST', '/api/v8/benchmarks/run', {'suite': 'all'})
        self.assertEqual(st, 200)
        self.assertEqual(run['external_network_calls'], 0)
        self.assertEqual(run['llm_calls'], 0)
        for sid, expected_total in (('open_research', 16), ('multimodal_v2', 14), ('cross_paper_v2', 14)):
            block = run['results'][sid]
            self.assertEqual(block['summary']['total_cases'], expected_total)
            self.assertEqual(block['summary']['passed_cases'], expected_total)
            self.assertTrue(block['summary']['all_passed'])

    def test_06_v7_endpoints_remain_100_percent_intact(self) -> None:
        st, sec = _http(self.base, 'GET', '/api/v7/security/audit')
        self.assertEqual(st, 200)
        self.assertTrue(sec['all_passed'])

        st, bm = _http(self.base, 'GET', '/api/v7/benchmark/suite')
        self.assertEqual(st, 200)
        self.assertIn('suites', bm)

    def test_07_v8_cli_subcommands_end_to_end(self) -> None:
        for argv, expected_substr in (
            (['v8-open-verify', '10.1038/nature14539'], 'metadata_only'),
            (['v8-figures-v2', 'fig_v8_portable_bar.png', '--portable-stdlib'], 'portable_stdlib_lightweight'),
            (['v8-evidence-network', '--preset', 'V8-CPN-14'], 'V8-CPN-14'),
            (['v8-benchmark', '--suite', 'cross_paper_v2'], '14/14 PASS'),
        ):
            buf_out = io.StringIO()
            buf_err = io.StringIO()
            with redirect_stdout(buf_out), redirect_stderr(buf_err):
                code = lh_cli.main(argv)
            self.assertEqual(code, 0, msg=f'CLI {argv} failed: stderr={buf_err.getvalue()}')
            self.assertIn(expected_substr, buf_out.getvalue())

        # SSRF blocked cleanly via CLI (non-zero exit)
        buf_out = io.StringIO()
        buf_err = io.StringIO()
        with redirect_stdout(buf_out), redirect_stderr(buf_err):
            code = lh_cli.main(['v8-open-verify', 'http://127.0.0.1/secret'])
        self.assertNotEqual(code, 0)
        self.assertIn('安全策略拦截', buf_err.getvalue())


if __name__ == '__main__':
    unittest.main()
