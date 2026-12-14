# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Unit tests for V5 Scientific Consistency Network & Impact Map (`prototype.consistency_network`)."""
from __future__ import annotations

import copy
import json
import socket
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

from prototype.consistency_network import (
    HONESTY_NOTICE,
    REPRODUCIBILITY_ABSENT_LABEL,
    SCHEMA,
    analyze_consistency_network,
)
from prototype.engine import digest, review
from prototype.ingest import ingest_document

REAL_SOURCES = Path(__file__).resolve().parents[1] / 'data' / 'real_sources'
QASPER_MUTATED_ZIP = REAL_SOURCES / 'dev' / '2105-03011' / 'mutated.zip'
QASPER_REPAIRED_ZIP = REAL_SOURCES / 'dev' / '2105-03011' / 'repaired.zip'
CASIMIR_ORIGINAL_ZIP = REAL_SOURCES / 'holdout' / '2403-00241' / 'original.zip'

VALID_EDGE_TYPES = frozenset({'finding_anchor', 'shared_paragraph', 'shared_table', 'shared_metric'})
REQUIRED_REPRO_KEYS = (
    'dataset_named',
    'data_split_stated',
    'evaluation_metrics',
    'baselines_compared',
    'hyperparameters_or_seed',
    'compute_environment',
    'statistical_uncertainty',
    'code_or_data_availability',
)
REQUIRED_CLAIM_FIELDS = (
    'claim_id',
    'section',
    'paragraph_id',
    'source_locator',
    'claim_text',
    'evidence_status',
    'supporting_anchors',
    'counterevidence_or_conflicts',
    'related_finding_ids',
    'provenance_tag',
)


def _load_zip_document(zip_path: Path) -> dict:
    payload = ingest_document(zip_path.name, zip_path.read_bytes())
    return payload['document']


def _make_table_paragraph(
    pid: str,
    number: str,
    caption: str,
    rows: list[list[str]],
    *,
    source_path: str = 'paper.tex',
    line_start: int = 30,
) -> dict:
    lines = [f'表 {number}\u3000{caption}']
    cells: list[list[list[int]]] = []
    offset = len(lines[0]) + 1  # +1 for newline
    for row in rows:
        line_parts = []
        row_cells = []
        cur = offset
        for idx, cell_text in enumerate(row):
            if idx > 0:
                line_parts.append(' | ')
                cur += 3
            start = cur
            end = start + len(cell_text)
            row_cells.append([start, end])
            line_parts.append(cell_text)
            cur = end
        line = ''.join(line_parts)
        lines.append(line)
        cells.append(row_cells)
        offset = cur + 1
    text = '\n'.join(lines)
    return {
        'id': pid,
        'kind': 'table',
        'text': text,
        'table': {
            'number': number,
            'caption': caption,
            'header_rows': 1,
            'label_columns': 1,
            'cells': cells,
        },
        'source_path': source_path,
        'source_ranges': [{'source_path': source_path, 'line_start': line_start, 'line_end': line_start + len(rows) + 1}],
    }


def _assert_all_edges_traceable(test: unittest.TestCase, doc: dict, rev: dict, result: dict) -> None:
    """Verify ZERO invented edges: every edge must map to a real document/finding/table/metric record."""
    impact = result['impact_network']
    nodes = {n['id']: n for n in impact['nodes']}
    edges = impact['edges']
    para_ids = {p['id'] for p in doc['manuscript']['paragraphs']}
    para_sections = result['paragraph_sections']
    finding_ids = {f['id'] for f in rev.get('findings', [])}
    defined_tables = {t['paragraph_id']: t for t in result['figure_table_audit']['defined_tables']}
    claim_by_id = {c['claim_id']: c for c in result['claim_matrix']}

    for edge in edges:
        test.assertIn(edge['edge_type'], VALID_EDGE_TYPES)
        test.assertIn(edge['source'], nodes, f"Dangling edge source: {edge}")
        test.assertIn(edge['target'], nodes, f"Dangling edge target: {edge}")
        test.assertNotEqual(edge['source'], edge['target'])
        ev = edge.get('trace_evidence')
        test.assertIsInstance(ev, dict)
        test.assertTrue(len(ev) > 0, f"Edge missing trace_evidence: {edge}")

        et = edge['edge_type']
        if et == 'shared_paragraph':
            pid = ev.get('paragraph_id')
            sid = ev.get('section_id')
            test.assertIn(pid, para_ids)
            test.assertEqual(para_sections.get(pid), sid)
        elif et == 'shared_table':
            tpid = ev.get('table_paragraph_id')
            citing = ev.get('citing_paragraph_id')
            test.assertIn(tpid, defined_tables)
            test.assertIn(citing, defined_tables[tpid]['referenced_by_paragraph_ids'])
        elif et == 'finding_anchor':
            fid = ev.get('finding_id')
            pid = ev.get('paragraph_id')
            test.assertIn(fid, finding_ids)
            test.assertIn(pid, para_ids)
            if 'claim_id' in ev:
                test.assertIn(ev['claim_id'], claim_by_id)
                test.assertIn(fid, claim_by_id[ev['claim_id']]['related_finding_ids'])
        elif et == 'shared_metric':
            test.assertTrue(ev.get('metric'))
            test.assertTrue(ev.get('split'))
            test.assertIn(ev.get('table_paragraph_id'), defined_tables)
            test.assertIn(ev.get('claim_paragraph_id'), para_ids)


class ConsistencyNetworkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.qasper_mutated = _load_zip_document(QASPER_MUTATED_ZIP)
        cls.qasper_mutated_review = review(copy.deepcopy(cls.qasper_mutated))
        cls.qasper_repaired = _load_zip_document(QASPER_REPAIRED_ZIP)
        cls.casimir_original = _load_zip_document(CASIMIR_ORIGINAL_ZIP)
        cls.casimir_original_review = review(copy.deepcopy(cls.casimir_original))

    def test_qasper_mutated_full_network_and_auditprobe_blast_radius(self) -> None:
        doc_before = copy.deepcopy(self.qasper_mutated)
        rev_before = copy.deepcopy(self.qasper_mutated_review)

        result = analyze_consistency_network(
            self.qasper_mutated,
            self.qasper_mutated_review,
            revision=self.qasper_repaired,
        )

        # Immutability & honesty guarantees
        self.assertEqual(self.qasper_mutated, doc_before)
        self.assertEqual(self.qasper_mutated_review, rev_before)
        self.assertTrue(result['ok'])
        self.assertEqual(result['schema_version'], SCHEMA)
        self.assertFalse(result['llm_called'])
        self.assertFalse(result['network_called'])
        self.assertEqual(result['honesty_notice'], HONESTY_NOTICE)
        self.assertEqual(result['input_hash'], digest(self.qasper_mutated))

        # Pure JSON serializability
        serialized = json.dumps(result, ensure_ascii=False, allow_nan=False)
        self.assertGreater(len(serialized), 500)

        # A. Sections
        sec_ids = {s['id'] for s in result['sections']}
        for expected in ('abstract', 'introduction', 'method', 'experiments', 'results', 'discussion', 'limitations'):
            self.assertIn(expected, sec_ids)
        lim_sec = next(s for s in result['sections'] if s['id'] == 'limitations')
        self.assertIn('PG1-P49', lim_sec['paragraph_ids'])
        self.assertIn('PG1-T6', lim_sec['paragraph_ids'])
        self.assertGreaterEqual(lim_sec['finding_count'], 1)
        self.assertIn('lh_audit_probe.tex', lim_sec['source_paths'])

        # B. Figure & Table Cross-Reference Integrity
        fta = result['figure_table_audit']
        self.assertEqual([t['id'] for t in fta['defined_tables']], [f'Table {i}' for i in range(1, 7)])
        self.assertEqual([f['id'] for f in fta['defined_figures']], ['Figure 1', 'Figure 2'])
        for ref in ('Table 1', 'Table 2', 'Table 3', 'Table 4', 'Table 5', 'Figure 1', 'Figure 2'):
            self.assertIn(ref, fta['referenced_ids'])
        self.assertEqual([u['id'] for u in fta['unreferenced_items']], ['Table 6'])
        self.assertEqual(fta['dangling_references'], [])
        self.assertEqual(fta['status'], 'unreferenced_items')

        # C. Claim Matrix schema & AuditProbe conflict claim
        self.assertGreater(len(result['claim_matrix']), 5)
        for row in result['claim_matrix']:
            for field in REQUIRED_CLAIM_FIELDS:
                self.assertIn(field, row)
            self.assertIn(
                row['evidence_status'],
                ('verified_by_rule', 'conflict_detected', 'needs_verification', 'candidate_unverified'),
            )
            self.assertIn(row['provenance_tag'], ('deterministic_fact', 'heuristic_extraction'))

        p49_claims = [c for c in result['claim_matrix'] if c['paragraph_id'] == 'PG1-P49']
        self.assertTrue(p49_claims)
        p49_claim = p49_claims[0]
        self.assertEqual(p49_claim['evidence_status'], 'conflict_detected')
        self.assertEqual(p49_claim['provenance_tag'], 'deterministic_fact')
        self.assertIn('ledger.table_conflict.accuracy.test.auditprobe', p49_claim['related_finding_ids'])
        self.assertEqual(p49_claim['source_locator']['source_path'], 'lh_audit_probe.tex')

        # D. Blast radius for AuditProbe links prose PG1-P49 and table PG1-T6 in lh_audit_probe.tex
        target_fid = 'ledger.table_conflict.accuracy.test.auditprobe'
        br = result['impact_network']['blast_radius'][target_fid]
        self.assertEqual(br['impact_level'], 'high')
        self.assertIn('PG1-P49', br['affected_paragraph_ids'])
        self.assertIn('PG1-T6', br['affected_paragraph_ids'])
        self.assertIn('lh_audit_probe.tex', br['direct_source_paths'])
        self.assertTrue(
            any(t['paragraph_id'] == 'PG1-T6' and t['source_path'] == 'lh_audit_probe.tex' for t in br['affected_tables']),
            f"Expected PG1-T6 in lh_audit_probe.tex in affected_tables, got: {br['affected_tables']}",
        )
        self.assertTrue(len(br['affected_sections']) >= 1)
        self.assertTrue(len(br['affected_claim_ids']) >= 2)
        self.assertTrue(len(br['propagation_paths']) >= 2)

        # E. Reproducibility checklist (8 facets, concrete verbatim matches)
        repro = result['reproducibility_profile']
        self.assertEqual(repro['total_facets'], 8)
        self.assertEqual(tuple(f['key'] for f in repro['facets']), REQUIRED_REPRO_KEYS)
        by_key = {f['key']: f for f in repro['facets']}
        self.assertEqual(by_key['hyperparameters_or_seed']['status'], 'detected')
        self.assertIn('PG1-P36', by_key['hyperparameters_or_seed']['matched_paragraph_ids'])
        self.assertEqual(by_key['compute_environment']['status'], 'detected')
        self.assertIn('PG1-P36', by_key['compute_environment']['matched_paragraph_ids'])
        self.assertEqual(by_key['data_split_stated']['status'], 'detected')
        self.assertIn('PG1-P27', by_key['data_split_stated']['matched_paragraph_ids'])

        # Comparative revision delta against repaired QASPER
        rev_delta = result['revision_delta']
        self.assertIsNotNone(rev_delta)
        self.assertEqual(rev_delta['mode'], 'document_comparison')
        self.assertLess(rev_delta['conflict_claims_delta'], 0)
        self.assertLess(rev_delta['high_impact_findings_delta'], 0)

        # Zero invented edges
        _assert_all_edges_traceable(self, self.qasper_mutated, self.qasper_mutated_review, result)

    def test_casimir_original_pg1_p63_claims_and_honest_repro_gap(self) -> None:
        result = analyze_consistency_network(self.casimir_original, self.casimir_original_review)

        self.assertTrue(result['ok'])
        self.assertFalse(result['llm_called'])
        self.assertFalse(result['network_called'])

        # Figure & table cross-refs on CASIMIR are completely consistent
        fta = result['figure_table_audit']
        self.assertEqual(fta['status'], 'consistent')
        self.assertEqual(len(fta['defined_tables']), 3)
        self.assertEqual(len(fta['defined_figures']), 5)
        self.assertEqual(fta['unreferenced_items'], [])
        self.assertEqual(fta['dangling_references'], [])

        # PG1-P63 quantitative claim (3,733 and 1,062) & linked conflict finding
        p63_det = [
            c for c in result['claim_matrix']
            if c['paragraph_id'] == 'PG1-P63' and c['provenance_tag'] == 'deterministic_fact'
        ]
        self.assertTrue(p63_det, 'Expected deterministic claim extracted from CASIMIR PG1-P63')
        claim = p63_det[0]
        self.assertEqual(claim['evidence_status'], 'conflict_detected')
        self.assertIn('3,733', claim['claim_text'])
        self.assertIn('1,062', claim['claim_text'])
        self.assertIn('3,733', claim['extracted_values'])
        self.assertIn('1,062', claim['extracted_values'])
        self.assertIn('ledger.count_conflict.sample.test', claim['related_finding_ids'])
        self.assertEqual(claim['section'], 'experiments')
        self.assertEqual(claim['source_locator']['source_path'], 'lrec-coling2024-example.tex')

        # Blast radius for CASIMIR sample count conflict
        br = result['impact_network']['blast_radius']['ledger.count_conflict.sample.test']
        self.assertEqual(br['impact_level'], 'high')
        self.assertIn('PG1-P63', br['affected_paragraph_ids'])
        self.assertIn(claim['claim_id'], br['affected_claim_ids'])
        self.assertTrue(any(s['section_id'] == 'experiments' for s in br['affected_sections']))

        # Reproducibility honesty: hyperparameters_or_seed is absent in CASIMIR -> honest label
        facets = {f['key']: f for f in result['reproducibility_profile']['facets']}
        self.assertEqual(facets['hyperparameters_or_seed']['status'], 'not_detected')
        self.assertEqual(facets['hyperparameters_or_seed']['status_label'], REPRODUCIBILITY_ABSENT_LABEL)
        self.assertEqual(facets['hyperparameters_or_seed']['matched_paragraph_ids'], [])
        self.assertEqual(facets['code_or_data_availability']['status'], 'detected')

        # Zero invented edges
        _assert_all_edges_traceable(self, self.casimir_original, self.casimir_original_review, result)

    def test_synthetic_dangling_figure_9_and_unreferenced_table_2(self) -> None:
        synthetic_doc = {
            'manuscript': {
                'title': 'Synthetic Cross-Reference & Consistency Audit',
                'claim_scope': 'local',
                'paragraphs': [
                    {'id': 'H1', 'kind': 'heading', 'level': 1, 'text': 'Abstract'},
                    {
                        'id': 'P1',
                        'text': 'We evaluate ResNet-18 on CIFAR-10 and obtain 88.5% test accuracy, matching Table 1.',
                        'source_path': 'paper.tex',
                        'source_ranges': [{'source_path': 'paper.tex', 'line_start': 5, 'line_end': 6}],
                    },
                    {'id': 'H2', 'kind': 'heading', 'level': 1, 'text': 'Experiments'},
                    {
                        'id': 'P2',
                        'text': 'As shown in Figure 1 and Figure 9, training converges steadily across epochs. 详见表 1。',
                        'source_path': 'paper.tex',
                        'source_ranges': [{'source_path': 'paper.tex', 'line_start': 20, 'line_end': 22}],
                    },
                    {
                        'id': 'F1',
                        'kind': 'caption',
                        'text': 'Figure 1: Training loss curve on CIFAR-10.',
                        'source_path': 'paper.tex',
                        'source_ranges': [{'source_path': 'paper.tex', 'line_start': 24, 'line_end': 24}],
                    },
                    {'id': 'H3', 'kind': 'heading', 'level': 1, 'text': 'Results'},
                    _make_table_paragraph(
                        'T1',
                        '1',
                        'CIFAR-10 accuracy (%)',
                        [['Method', 'Test accuracy'], ['ResNet-18', '88.5']],
                        source_path='paper.tex',
                        line_start=30,
                    ),
                    _make_table_paragraph(
                        'T2',
                        '2',
                        'Ablation on weight decay',
                        [['Setting', 'Test accuracy'], ['Base', '87.2']],
                        source_path='paper.tex',
                        line_start=40,
                    ),
                ],
            },
            'experiment': {
                'reported_accuracy': 0.885,
                'reported_accuracy_decimals': 3,
                'sites': ['CIFAR-10'],
                'train_ids': ['tr-1', 'tr-2'],
                'test_rows': [
                    {'id': 'te-1', 'y_true': 1, 'y_pred': 1},
                    {'id': 'te-2', 'y_true': 0, 'y_pred': 0},
                ],
            },
            'references': [],
        }

        rev = review(copy.deepcopy(synthetic_doc))
        result = analyze_consistency_network(synthetic_doc, rev)

        fta = result['figure_table_audit']
        self.assertEqual(fta['status'], 'dangling_reference')
        self.assertEqual([t['id'] for t in fta['defined_tables']], ['Table 1', 'Table 2'])
        self.assertEqual([f['id'] for f in fta['defined_figures']], ['Figure 1'])

        # Dangling Figure 9 detected with exact citing paragraph P2
        dangling_ids = [d['id'] for d in fta['dangling_references']]
        self.assertEqual(dangling_ids, ['Figure 9'])
        self.assertEqual(fta['dangling_references'][0]['paragraph_ids'], ['P2'])

        # Unreferenced Table 2 detected with exact table paragraph T2
        unref_ids = [u['id'] for u in fta['unreferenced_items']]
        self.assertEqual(unref_ids, ['Table 2'])
        self.assertEqual(fta['unreferenced_items'][0]['paragraph_id'], 'T2')

        # Corroborated prose metric (88.5% in P1 matching T1) is marked verified_by_rule
        p1_claims = [c for c in result['claim_matrix'] if c['paragraph_id'] == 'P1' and c['provenance_tag'] == 'deterministic_fact']
        self.assertTrue(p1_claims)
        self.assertEqual(p1_claims[0]['evidence_status'], 'verified_by_rule')

        # Absent reproducibility facets report honest non-error notice
        facets = {f['key']: f for f in result['reproducibility_profile']['facets']}
        self.assertEqual(facets['compute_environment']['status'], 'not_detected')
        self.assertEqual(facets['compute_environment']['status_label'], REPRODUCIBILITY_ABSENT_LABEL)
        self.assertEqual(facets['code_or_data_availability']['status'], 'not_detected')
        self.assertEqual(facets['code_or_data_availability']['status_label'], REPRODUCIBILITY_ABSENT_LABEL)

        # Zero invented edges
        _assert_all_edges_traceable(self, synthetic_doc, rev, result)

    def test_zero_network_zero_llm_and_strict_determinism(self) -> None:
        def _forbid(*_args, **_kwargs):
            raise AssertionError('Consistency network must NEVER invoke network or LLM calls!')

        with mock.patch.object(urllib.request, 'urlopen', side_effect=_forbid), \
             mock.patch.object(socket, 'create_connection', side_effect=_forbid):
            run_a = analyze_consistency_network(self.qasper_mutated, self.qasper_mutated_review)
            run_b = analyze_consistency_network(self.qasper_mutated, self.qasper_mutated_review)

        self.assertFalse(run_a['llm_called'])
        self.assertFalse(run_a['network_called'])
        self.assertEqual(
            json.dumps(run_a, ensure_ascii=False, sort_keys=True),
            json.dumps(run_b, ensure_ascii=False, sort_keys=True),
        )

    def test_plural_chinese_and_latex_label_cross_references(self) -> None:
        doc = {
            'manuscript': {
                'title': 'Cross-Reference Syntax Coverage',
                'claim_scope': 'local',
                'paragraphs': [
                    {'id': 'H1', 'kind': 'heading', 'level': 1, 'text': 'Results'},
                    {
                        'id': 'P1',
                        'text': 'Tables 1 and 2 summarize metrics; see Fig. 3 and 图 2 for curves. Also refer to \\ref{tab:extra}.',
                    },
                    _make_table_paragraph('T1', '1', 'Main results', [['Method', 'F1'], ['Ours', '90.1']]),
                    _make_table_paragraph('T2', '2', 'Secondary results', [['Method', 'F1'], ['Base', '85.0']]),
                    {'id': 'T3', 'kind': 'caption', 'text': 'Table 3: Extra breakdown \\label{tab:extra}'},
                    {'id': 'F2', 'kind': 'caption', 'text': '图 2\u3000消融实验曲线'},
                ],
            },
            'experiment': {'train_ids': [], 'test_rows': [], 'sites': []},
            'references': [],
        }
        result = analyze_consistency_network(doc)
        fta = result['figure_table_audit']
        for expected_ref in ('Table 1', 'Table 2', 'Table 3', 'Figure 2', 'Figure 3'):
            self.assertIn(expected_ref, fta['referenced_ids'])
        self.assertEqual([d['id'] for d in fta['dangling_references']], ['Figure 3'])
        self.assertEqual(fta['unreferenced_items'], [])
        self.assertEqual(fta['status'], 'dangling_reference')

        with self.assertRaises(ValueError):
            analyze_consistency_network({'invalid': True})


if __name__ == '__main__':
    unittest.main()
