# Copyright (c) 2026 LunHeng. Apache-2.0.
"""End-to-end HTTP integration tests for LunHeng Flagship V7 full stack."""
from __future__ import annotations

import base64
import json
from pathlib import Path
import sys
import tempfile
from threading import Thread
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

DEMO_ROOT = Path(__file__).resolve().parents[2]
if str(DEMO_ROOT) not in sys.path:
    sys.path.insert(0, str(DEMO_ROOT))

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


class V7FullIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix='lh_v7_int_')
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

    def test_01_v7_health_assets_tools_and_security_audit(self) -> None:
        st, health = _http(self.base, 'GET', '/api/health')
        self.assertEqual(st, 200)
        self.assertTrue(health['ok'])

        st, v7_tools = _http(self.base, 'GET', '/api/v7/tools')
        self.assertEqual(st, 200)
        self.assertEqual(v7_tools['schema'], 'lunheng.tool-registry.v7')
        self.assertEqual(len(v7_tools['tools']), 16)
        tool_names = {t['name'] for t in v7_tools['tools']}
        self.assertTrue({'claim_strength_audit', 'rebuttal_verification', 'multimodal_figure_audit', 'cross_paper_verification'} <= tool_names)

        st, sec = _http(self.base, 'GET', '/api/v7/security/audit')
        self.assertEqual(st, 200)
        self.assertEqual(sec['schema_version'], 'lunheng.security-compliance.v7')
        self.assertEqual(sec['total_checks'], 12)
        self.assertEqual(sec['passed_checks'], 12)
        self.assertTrue(sec['all_passed'])

    def test_02_v7_multimodal_figures_real_qasper_and_svg_upload(self) -> None:
        st, loaded = _http(self.base, 'POST', '/api/load-fixture', {'fixture_id': 'qasper_mutated'})
        self.assertEqual(st, 200)
        doc = loaded['document']

        st, figs = _http(self.base, 'POST', '/api/v7/figures/analyze', {
            'document': doc,
            'fixture_id': 'qasper_mutated',
        })
        self.assertEqual(st, 200)
        self.assertEqual(figs['schema_version'], 'lunheng.multimodal-figures.v7')
        self.assertGreaterEqual(len(figs['figures']), 2)
        self.assertEqual(figs['resolved_archive'], 'original.zip')

        svg_path = DEMO_ROOT / 'prototype' / 'data' / 'v7_figures' / 'fig_vector_bar_chart.svg'
        b64 = base64.b64encode(svg_path.read_bytes()).decode('ascii')
        st, up = _http(self.base, 'POST', '/api/v7/figures/analyze', {
            'image_base64': b64,
            'filename': 'fig_vector_bar_chart.svg',
            'caption': 'Figure 1. Accuracy comparison of Treatment A vs Control.',
        })
        self.assertEqual(st, 200)
        self.assertEqual(len(up['figures']), 1)
        self.assertEqual(up['figures'][0]['chart_type'], 'bar_chart')

    def test_03_v7_cross_paper_evidence_and_deep_quality(self) -> None:
        doc = {
            'manuscript': {
                'title': 'Cross-Paper & Deep Quality V7 Integration Probe',
                'paragraphs': [
                    {'id': 'P1', 'kind': 'heading', 'text': 'Methods'},
                    {'id': 'P2', 'kind': 'paragraph', 'text': 'In this observational retrospective cohort (N=18), biomarker X correlated with recovery (r=0.12, mean=10.0, SD=4.0, SE=2.5, 95% CI [12.0, 8.0], p=0.04).'},
                    {'id': 'P3', 'kind': 'paragraph', 'text': 'Therefore, biomarker X proves causation and universally cures all patients worldwide [R1].'},
                    {'id': 'P4', 'kind': 'paragraph', 'text': 'Dasigi et al. [R2] reported QASPER contains 1,585 NLP papers with 5,049 questions.'},
                ],
            },
            'references': [
                {'id': 'R1', 'title': 'Paywalled Restricted Clinical Trial', 'access_tier': 'restricted_access', 'year': 2024},
                {'id': 'R2', 'title': 'A Dataset of Information-Seeking Questions and Answers Anchored in Research Papers', 'arxiv': '2105.03011', 'year': 2021},
            ],
            'experiment': {},
        }
        st, cp = _http(self.base, 'POST', '/api/v7/cross-paper/verify', {'document': doc, 'allow_network': False})
        self.assertEqual(st, 200)
        self.assertEqual(cp['schema_version'], 'lunheng.cross-paper-evidence.v7')
        verdicts = {v['citation_ref']: v['verdict'] for v in cp.get('verifications') or []}
        self.assertEqual(verdicts.get('R1'), 'unverifiable')

        st, dq = _http(self.base, 'POST', '/api/v7/deep-quality', {'document': doc, 'template_id': 'nature_portfolio_ref_v1'})
        self.assertEqual(st, 200)
        self.assertEqual(dq['schema_version'], 'lunheng.deep-quality.v7')
        self.assertGreaterEqual(len(dq.get('claim_strength_risks') or []), 1)
        self.assertTrue(all(r.get('auto_rewrite_applied') is False for r in dq['claim_strength_risks']))
        self.assertIn('statistical_audit', dq)

    def test_04_v7_project_knowledge_space_isolation_and_author_only_gate(self) -> None:
        st, pa = _http(self.base, 'POST', '/api/projects', {'name': 'V7 Isolated Alpha', 'venue_target': 'ACL'})
        self.assertEqual(st, 200)
        pid_a = pa['project']['id']
        st, pb = _http(self.base, 'POST', '/api/projects', {'name': 'V7 Isolated Beta', 'venue_target': 'Nature'})
        self.assertEqual(st, 200)
        pid_b = pb['project']['id']

        # Non-author trying to write confirmed_fact MUST be blocked with 403!
        st, blocked = _http(self.base, 'POST', '/api/v7/project-space/memory', {
            'project_id': pid_a,
            'memory_type': 'confirmed_fact',
            'actor': 'agent',
            'title': 'Model hallucinated fact',
            'content': 'Agent attempted to write directly into confirmed_fact.',
        })
        self.assertEqual(st, 403)
        self.assertEqual(blocked.get('gate'), 'author_only_confirmed_fact')

        # Author writing confirmed_fact succeeds in Project A
        st, ok_mem = _http(self.base, 'POST', '/api/v7/project-space/memory', {
            'project_id': pid_a,
            'memory_type': 'confirmed_fact',
            'actor': 'author',
            'title': 'Author verified sample size',
            'content': 'Primary cohort N=120 verified from raw ledger.',
            'source_locator': 'P2',
        })
        self.assertEqual(st, 200)
        mem_id = ok_mem['memory']['memory_id']

        # Project B MUST NOT see Project A's memory and cross-project delete MUST return 404
        st, sp_b = _http(self.base, 'GET', f'/api/v7/project-space?project_id={pid_b}')
        self.assertEqual(st, 200)
        self.assertFalse(any(m['memory_id'] == mem_id for m in sp_b.get('memories') or []))

        st, _ = _http(self.base, 'DELETE', f'/api/v7/project-space/memory?project_id={pid_b}&memory_id={mem_id}')
        self.assertEqual(st, 404)

        st, _ = _http(self.base, 'DELETE', f'/api/v7/project-space/memory?project_id={pid_a}&memory_id={mem_id}')
        self.assertEqual(st, 200)

    def test_05_v7_four_benchmark_suites_and_privacy_gate(self) -> None:
        st, meta = _http(self.base, 'GET', '/api/v7/benchmark/suite')
        self.assertEqual(st, 200)
        self.assertEqual(len(meta['suites']), 4)

        st, core = _http(self.base, 'POST', '/api/v7/benchmark/run', {'suite': 'core', 'repeats': 1, 'modes': ['pure_rules_v5', 'v7_agent_planner']})
        self.assertEqual(st, 200)
        self.assertEqual(core['mode_metrics']['v7_agent_planner']['f1'], 1.0)
        self.assertEqual(core['mode_metrics']['v7_agent_planner']['passed_cases'], 15)

        st, mm = _http(self.base, 'POST', '/api/v7/benchmark/run', {'suite': 'multimodal'})
        self.assertEqual(st, 200)
        self.assertEqual(mm['passed_cases'], 12)

        st, cp = _http(self.base, 'POST', '/api/v7/benchmark/run', {'suite': 'cross_paper'})
        self.assertEqual(st, 200)
        self.assertEqual(cp['passed_cases'], 12)

        # Multi-model WITHOUT external transmission consent -> 0 live calls
        st, mme = _http(self.base, 'POST', '/api/v7/benchmark/run', {
            'suite': 'multi_model',
            'repeats': 1,
            'allow_live_llm': True,
            'allow_external_transmission': False,
        })
        self.assertEqual(st, 200)
        self.assertFalse(mme['live_llm_used'])


if __name__ == '__main__':
    unittest.main()
