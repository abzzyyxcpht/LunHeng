"""Offline unit tests for connector_probe.py (AcademicCitationConnector bridge,
Ecosystem Hub live sandbox presets, anti-SSRF defense, and Investigator Tool #7).

Zero external network calls, zero API keys.
"""
from __future__ import annotations

import asyncio
import sys
import unittest
from unittest.mock import patch

from prototype import connector_probe


class ConnectorProbeTests(unittest.TestCase):
    def test_real_connector_loaded_without_sys_path_pollution(self):
        self.assertTrue(connector_probe.CONNECTOR_MODULE_PATH.is_file())
        self.assertEqual(connector_probe.AcademicCitationConnector.__name__, 'AcademicCitationConnector')
        asset_dir = str(connector_probe.CONNECTOR_MODULE_PATH.parent)
        self.assertNotIn(asset_dir, sys.path)

    def test_four_required_sandbox_presets_present(self):
        ids = [p['id'] for p in connector_probe.CONNECTOR_SANDBOX_PRESETS]
        self.assertEqual(
            ids,
            [
                'crossref_match',
                'crossref_year_mismatch',
                'arxiv_casimir_match',
                'ssrf_attack_blocked',
            ],
        )
        for preset in connector_probe.CONNECTOR_SANDBOX_PRESETS:
            for key in ('id', 'label', 'description', 'provider', 'identifier'):
                self.assertTrue(preset.get(key), f'missing {key} in preset {preset}')

    @patch('urllib.request.build_opener', side_effect=AssertionError('must never access live network'))
    def test_preset_crossref_match(self, _mock_opener):
        res = connector_probe.run_connector_sandbox({'preset_id': 'crossref_match'})
        self.assertTrue(res['ok'])
        self.assertEqual(res['preset_id'], 'crossref_match')
        self.assertEqual(res['provider'], 'crossref')
        self.assertEqual(res['normalized_identifier'], '10.18653/v1/2021.naacl-main.365')
        self.assertEqual(res['status'], 'metadata_match')
        self.assertFalse(res['blocked'])
        self.assertFalse(res['anti_ssrf_triggered'])
        self.assertEqual(res['mismatched_fields'], [])
        self.assertEqual(res['full_text_status'], 'unverified')
        self.assertEqual(res['support_status'], 'unverified')
        self.assertIn('未读取全文', res['epistemic_notice'])
        self.assertEqual(len(res['metadata_hash']), 64)
        self.assertEqual(res['external_network_calls'], 0)
        self.assertEqual(res['mock_transport_calls'], 1)
        self.assertIn('AcademicCitationConnector', res['connector_class'])
        self.assertGreaterEqual(len(res['trace']), 3)

    @patch('urllib.request.build_opener', side_effect=AssertionError('must never access live network'))
    def test_preset_crossref_year_mismatch(self, _mock_opener):
        res = connector_probe.run_connector_sandbox({'preset_id': 'crossref_year_mismatch'})
        self.assertTrue(res['ok'])
        self.assertEqual(res['status'], 'metadata_mismatch')
        self.assertFalse(res['blocked'])
        self.assertFalse(res['anti_ssrf_triggered'])
        self.assertIn('year', res['mismatched_fields'])
        self.assertIn('first_author', res['mismatched_fields'])
        self.assertEqual(res['full_text_status'], 'unverified')
        self.assertEqual(res['external_network_calls'], 0)

    @patch('urllib.request.build_opener', side_effect=AssertionError('must never access live network'))
    def test_preset_arxiv_casimir_match(self, _mock_opener):
        res = connector_probe.run_connector_sandbox({'preset_id': 'arxiv_casimir_match'})
        self.assertTrue(res['ok'])
        self.assertEqual(res['provider'], 'arxiv')
        self.assertEqual(res['normalized_identifier'], '2403.00241v1')
        self.assertEqual(res['status'], 'metadata_match')
        self.assertFalse(res['blocked'])
        self.assertFalse(res['anti_ssrf_triggered'])
        self.assertEqual(res['metadata']['year'], 2024)
        self.assertIn('Valentin Goulet', res['metadata']['authors'])
        self.assertEqual(res['full_text_status'], 'unverified')
        self.assertEqual(len(res['metadata_hash']), 64)
        self.assertEqual(res['external_network_calls'], 0)

    @patch('urllib.request.build_opener', side_effect=AssertionError('must never access live network'))
    def test_preset_ssrf_attack_blocked_before_transport(self, _mock_opener):
        res = connector_probe.run_connector_sandbox({'preset_id': 'ssrf_attack_blocked'})
        self.assertTrue(res['ok'])
        self.assertEqual(res['status'], 'invalid')
        self.assertTrue(res['blocked'])
        self.assertTrue(res['anti_ssrf_triggered'])
        self.assertIsNone(res['normalized_identifier'])
        self.assertIsNone(res['metadata'])
        self.assertEqual(res['mock_transport_calls'], 0)
        self.assertEqual(res['external_network_calls'], 0)
        self.assertEqual(res['trace'][0]['status'], 'blocked')

    @patch('urllib.request.build_opener', side_effect=AssertionError('must never access live network'))
    def test_additional_ssrf_vectors_blocked(self, _mock_opener):
        attacks = [
            ('crossref', 'http://169.254.169.254/latest/meta-data/'),
            ('crossref', 'https://evil.example.com/10.18653/v1/2021.naacl-main.365?token=leak'),
            ('crossref', 'https://doi.org@evil.example/10.1000/abc'),
            ('crossref', 'file:///etc/passwd'),
            ('arxiv', 'http://127.0.0.1:8770/api/model-config'),
            ('arxiv', 'https://evil.example.com/abs/2403.00241v1'),
        ]
        for provider, malicious in attacks:
            with self.subTest(provider=provider, malicious=malicious):
                res = connector_probe.run_connector_sandbox({
                    'provider': provider,
                    'identifier': malicious,
                })
                self.assertEqual(res['status'], 'invalid')
                self.assertTrue(res['blocked'])
                self.assertTrue(res['anti_ssrf_triggered'])
                self.assertEqual(res['mock_transport_calls'], 0)

    def test_unknown_preset_raises_and_unknown_valid_doi_is_not_found(self):
        with self.assertRaises(ValueError):
            connector_probe.run_connector_sandbox({'preset_id': 'does_not_exist'})

        res = connector_probe.run_connector_sandbox({
            'provider': 'crossref',
            'identifier': '10.9999/unseen-valid-doi',
        })
        self.assertEqual(res['status'], 'not_found')
        self.assertFalse(res['blocked'])
        self.assertEqual(res['external_network_calls'], 0)

    @patch('urllib.request.build_opener', side_effect=AssertionError('must never access live network'))
    def test_investigator_citation_tool_local_function_invocation(self, _mock_opener):
        from openjiuwen.core.foundation.tool import LocalFunction

        # 1. Zero-arg factory (standalone tool registration)
        tool = connector_probe.build_investigator_citation_tool()
        self.assertIsInstance(tool, LocalFunction)
        self.assertEqual(tool.card.name, 'verify_citation_metadata')
        self.assertEqual(tool.card.id, 'verify_citation_metadata')

        # 1a. Known Crossref DOI -> offline metadata match + explicit connector descriptor
        r_doi = asyncio.run(tool.invoke({
            'identifier': '10.18653/v1/2021.naacl-main.365',
            'expected_year': 2021,
            'expected_first_author': 'Dasigi',
        }))
        self.assertEqual(r_doi['status'], 'metadata_match')
        self.assertTrue(r_doi['read_only'])
        self.assertEqual(r_doi['external_network_calls'], 0)
        self.assertEqual(r_doi['full_text_status'], 'unverified')
        self.assertEqual(r_doi['connector_descriptor']['provider'], 'crossref')
        self.assertFalse(r_doi['connector_descriptor']['live_network_executed'])

        # 1b. Known arXiv ID -> auto-detected arXiv match
        r_arxiv = asyncio.run(tool.invoke({
            'identifier': '2403.00241v1',
            'expected_year': 2024,
        }))
        self.assertEqual(r_arxiv['status'], 'metadata_match')
        self.assertEqual(r_arxiv['provider'], 'arxiv')
        self.assertEqual(r_arxiv['connector_descriptor']['method'], 'verify_arxiv')

        # 1c. Unknown valid DOI -> format_valid_offline (not falsely claimed as external 404)
        r_offline = asyncio.run(tool.invoke({'identifier': '10.1145/3531146.3533123'}))
        self.assertEqual(r_offline['status'], 'format_valid_offline')
        self.assertTrue(r_offline['format_valid'])
        self.assertEqual(r_offline['external_network_calls'], 0)
        self.assertIn('api.crossref.org/works/', r_offline['connector_descriptor']['endpoint_url'])

        # 1d. SSRF attack via ReAct tool -> blocked deterministically
        r_ssrf = asyncio.run(tool.invoke({'identifier': 'http://127.0.0.1:8770/api/model-config'}))
        self.assertEqual(r_ssrf['status'], 'invalid')
        self.assertTrue(r_ssrf['blocked'])
        self.assertTrue(r_ssrf['anti_ssrf_triggered'])
        self.assertIsNone(r_ssrf['connector_descriptor'])

        # 2. Bound to manuscript doc with local references registry
        doc = {
            'references': [
                {
                    'id': 'R1',
                    'paragraph_id': 'P2',
                    'title': 'A Dataset of Information-Seeking Questions and Answers Anchored in Research Papers',
                    'doi': '10.18653/v1/2021.naacl-main.365',
                    'year': 2021,
                },
                {
                    'id': 'R2',
                    'paragraph_id': 'P4',
                    'title': 'Unregistered Manuscript Without Identifier',
                },
            ]
        }
        bound_tool = connector_probe.build_investigator_citation_tool(doc)
        r_ref1 = asyncio.run(bound_tool.invoke({'identifier': 'R1'}))
        self.assertEqual(r_ref1['status'], 'metadata_match')
        self.assertEqual(r_ref1['local_registry_match']['id'], 'R1')
        self.assertEqual(r_ref1['normalized_identifier'], '10.18653/v1/2021.naacl-main.365')

        r_ref2 = asyncio.run(bound_tool.invoke({'identifier': 'R2'}))
        self.assertEqual(r_ref2['status'], 'local_registry_only')
        self.assertEqual(r_ref2['local_registry_match']['id'], 'R2')
        self.assertIsNone(r_ref2['connector_descriptor'])


if __name__ == '__main__':
    unittest.main()
