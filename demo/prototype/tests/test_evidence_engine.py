# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Comprehensive unit tests for V6 Evidence Intelligence, 12-Node-Type Graph & Cross-Version Invalidation."""
from __future__ import annotations

import copy
import json
import re
import shutil
import socket
import subprocess
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

from prototype.engine import review
from prototype.evidence_engine import (
    GRAPH_NODE_TYPES,
    INSUFFICIENT_VERDICT_LABEL,
    INVALIDATION_SCHEMA,
    INVALIDATION_TYPES,
    SCHEMA,
    analyze_evidence_intelligence,
    detect_evidence_invalidation,
    run_qasper_invalidation_demo,
)
from prototype.ingest import ingest_document

DEMO_ROOT = Path(__file__).resolve().parents[2]
REAL_SOURCES = DEMO_ROOT / 'prototype' / 'data' / 'real_sources'
QASPER_MUTATED_ZIP = REAL_SOURCES / 'dev' / '2105-03011' / 'mutated.zip'
QASPER_REPAIRED_ZIP = REAL_SOURCES / 'dev' / '2105-03011' / 'repaired.zip'
V6_JS_PATH = DEMO_ROOT / 'prototype' / 'web' / 'v6_evidence_intel.js'

REQUIRED_BUCKET_KEYS = (
    'direct_evidence',
    'indirect_evidence',
    'contradictory_evidence',
    'missing_evidence',
    'unverified_evidence',
)
REQUIRED_FACTOR_KEYS = (
    'has_direct_verbatim_basis',
    'deterministic_rule_checked',
    'source_reliability',
    'context_bias_warning',
    'has_counterevidence',
    'citation_error_detected',
    'requires_human_confirmation',
)
REQUIRED_CLAIM_FIELDS = (
    'claim_id',
    'paragraph_id',
    'source_locator',
    'section_key',
    'section_label',
    'claim_type',
    'claim_text',
    'evidence_buckets',
    'citations',
    'verification_method',
    'model_involvement',
    'rule_status',
    'human_confirmation_status',
    'updated_at',
    'credibility',
)
REQUIRED_INVALIDATION_FIELDS = (
    'invalidation_id',
    'invalidation_type',
    'severity',
    'claim_id',
    'finding_ids',
    'rebuttal_indices',
    'before_locator',
    'after_locator',
    'before_excerpt',
    'after_excerpt',
    'reason',
    'recommended_action',
    'targeted_recheck_payload',
)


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
    offset = len(lines[0]) + 1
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


def _build_rich_manuscript() -> dict:
    return {
        'manuscript': {
            'title': 'Controlled Classification Benchmark with Multi-Facet Evidence',
            'claim_scope': 'global',
            'paragraphs': [
                {'id': 'H1', 'kind': 'heading', 'level': 1, 'text': 'Methods'},
                {
                    'id': 'P_METHOD',
                    'text': 'We train ResNet-18 on CIFAR-10 using learning rate 0.001, batch size 32, and disjoint train/test splits (4 train, 4 test).',
                    'source_path': 'sections/method.tex',
                    'source_ranges': [{'source_path': 'sections/method.tex', 'line_start': 10, 'line_end': 12}],
                },
                {'id': 'H2', 'kind': 'heading', 'level': 1, 'text': 'Experiments'},
                {
                    'id': 'P_EXP',
                    'text': 'We evaluate all baselines on the large test subset in Figure 1 with statistically significant gains \\cite{smith2020}.',
                    'source_path': 'sections/exp.tex',
                    'source_ranges': [{'source_path': 'sections/exp.tex', 'line_start': 20, 'line_end': 22}],
                },
                {
                    'id': 'F1',
                    'kind': 'caption',
                    'text': 'Figure 1: Convergence curve on CIFAR-10 test split.',
                    'source_path': 'sections/exp.tex',
                    'source_ranges': [{'source_path': 'sections/exp.tex', 'line_start': 25, 'line_end': 25}],
                },
                {'id': 'H3', 'kind': 'heading', 'level': 1, 'text': 'Results'},
                {
                    'id': 'P_RES_OK',
                    'text': 'ResNet-18 achieves 75% test accuracy on CIFAR-10, matching Table 1.',
                    'source_path': 'sections/results.tex',
                    'source_ranges': [{'source_path': 'sections/results.tex', 'line_start': 30, 'line_end': 31}],
                },
                {
                    'id': 'P_RES_CONFLICT',
                    'text': 'On the same benchmark, AltNet reaches 92.4% test accuracy in our run.',
                    'source_path': 'sections/results.tex',
                    'source_ranges': [{'source_path': 'sections/results.tex', 'line_start': 35, 'line_end': 36}],
                },
                _make_table_paragraph(
                    'T1',
                    '1',
                    'CIFAR-10 Test Accuracy (%)',
                    [
                        ['Method', 'Test accuracy'],
                        ['ResNet-18', '75'],
                        ['AltNet', '88.1'],
                    ],
                    source_path='sections/results.tex',
                    line_start=40,
                ),
                {'id': 'H4', 'kind': 'heading', 'level': 1, 'text': 'Discussion'},
                {
                    'id': 'P_CONC',
                    'text': 'We conclude that our approach generalizes universally across all sources, supported by R1.',
                    'source_path': 'sections/discussion.tex',
                    'source_ranges': [{'source_path': 'sections/discussion.tex', 'line_start': 60, 'line_end': 62}],
                },
                {'id': 'H5', 'kind': 'heading', 'level': 1, 'text': 'Appendix'},
                {
                    'id': 'P_APP',
                    'text': 'Additional diagnostic notes are archived in the supplementary material.',
                    'source_path': 'sections/appendix.tex',
                    'source_ranges': [{'source_path': 'sections/appendix.tex', 'line_start': 80, 'line_end': 81}],
                },
            ],
        },
        'experiment': {
            'train_ids': ['tr-1', 'tr-2', 'tr-3', 'tr-4'],
            'test_rows': [
                {'id': 'te-1', 'y_true': 1, 'y_pred': 1},
                {'id': 'te-2', 'y_true': 0, 'y_pred': 0},
                {'id': 'te-3', 'y_true': 1, 'y_pred': 1},
                {'id': 'te-4', 'y_true': 0, 'y_pred': 1},
            ],
            'reported_accuracy': 0.75,
            'reported_accuracy_decimals': 1,
            'sites': ['CIFAR-10-local'],
        },
        'references': [
            {
                'id': 'R1',
                'title': 'Foundations of Empirical Generalization',
                'authors': 'A. Smith',
                'year': 2020,
                'doi': '10.1000/smith2020',
                'paragraph_id': 'P_CONC',
                'access': 'metadata-only',
            }
        ],
    }


def _assert_graph_zero_invented_edges(test: unittest.TestCase, kg: dict) -> None:
    node_map = {n['id']: n for n in kg['nodes']}
    for node in kg['nodes']:
        test.assertIn(node['type'], GRAPH_NODE_TYPES)
        for field in ('id', 'type', 'label', 'summary', 'paragraph_id', 'finding_id', 'section_key', 'evidence_gap', 'invalidated'):
            test.assertIn(field, node)
        test.assertIsInstance(node['evidence_gap'], bool)
        test.assertIsInstance(node['invalidated'], bool)

    for edge in kg['edges']:
        test.assertIn(edge['source'], node_map, f'Dangling edge source: {edge}')
        test.assertIn(edge['target'], node_map, f'Dangling edge target: {edge}')
        test.assertNotEqual(edge['source'], edge['target'])
        test.assertIn(edge['provenance'], ('deterministic_fact', 'structural_link'))
        test.assertTrue(edge['relation'])
        test.assertTrue(edge['reason'])
        test.assertIsInstance(edge.get('trace_evidence'), dict)
        test.assertGreater(len(edge['trace_evidence']), 0, f'Edge missing trace_evidence: {edge}')


class EvidenceEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.qasper_mutated = ingest_document(
            QASPER_MUTATED_ZIP.name, QASPER_MUTATED_ZIP.read_bytes()
        )['document']
        cls.qasper_mutated_review = review(copy.deepcopy(cls.qasper_mutated))
        cls.qasper_repaired = ingest_document(
            QASPER_REPAIRED_ZIP.name, QASPER_REPAIRED_ZIP.read_bytes()
        )['document']
        cls.qasper_repaired_review = review(copy.deepcopy(cls.qasper_repaired))

    def test_five_evidence_buckets_schema_and_zero_opaque_scores(self) -> None:
        doc = _build_rich_manuscript()
        doc_snapshot = copy.deepcopy(doc)
        rev = review(copy.deepcopy(doc))
        rev_snapshot = copy.deepcopy(rev)

        res = analyze_evidence_intelligence(doc, rev)

        self.assertEqual(doc, doc_snapshot)
        self.assertEqual(rev, rev_snapshot)
        self.assertTrue(res['ok'])
        self.assertEqual(res['schema_version'], SCHEMA)
        self.assertFalse(res['llm_called'])
        self.assertFalse(res['network_called'])
        self.assertTrue(res['claims'])

        # Pure JSON serializable with no NaN
        dumped = json.dumps(res, ensure_ascii=False, allow_nan=False)
        self.assertGreater(len(dumped), 500)

        for clm in res['claims']:
            for field in REQUIRED_CLAIM_FIELDS:
                self.assertIn(field, clm)
            buckets = clm['evidence_buckets']
            self.assertEqual(tuple(buckets.keys()), REQUIRED_BUCKET_KEYS)
            for b_list in buckets.values():
                self.assertIsInstance(b_list, list)

            self.assertIn(clm['verification_method'], ('deterministic_rule', 'heuristic_scan', 'hybrid'))
            self.assertIn(clm['human_confirmation_status'], ('pending_author', 'confirmed_by_author', 'resolved_by_rule'))
            self.assertRegex(clm['updated_at'], r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}')

            cred = clm['credibility']
            self.assertIn(
                cred['level'],
                ('verified_deterministic', 'contradicted', 'partially_supported', 'insufficient_evidence'),
            )
            # Zero opaque numeric credibility scores
            for banned_key in ('score', 'credibility_score', 'confidence_score', 'numeric_score', 'rating'):
                self.assertNotIn(banned_key, cred)
            self.assertTrue(cred['explanation'])
            self.assertTrue(cred['absence_of_counterevidence_is_not_proof'])
            factor_keys = [f['key'] for f in cred['factors']]
            self.assertEqual(tuple(factor_keys), REQUIRED_FACTOR_KEYS)

        # ResNet-18 75% matches Table 1 (75) and computed_facts (3/4 = 75%) -> verified_deterministic
        ok_claims = [c for c in res['claims'] if c['paragraph_id'] == 'P_RES_OK']
        self.assertTrue(ok_claims)
        self.assertEqual(ok_claims[0]['credibility']['level'], 'verified_deterministic')
        self.assertGreater(len(ok_claims[0]['evidence_buckets']['direct_evidence']), 0)

        # AltNet 92.4% conflicts with Table 1 (88.1) -> contradicted
        conflict_claims = [c for c in res['claims'] if c['paragraph_id'] == 'P_RES_CONFLICT']
        self.assertTrue(conflict_claims)
        self.assertEqual(conflict_claims[0]['credibility']['level'], 'contradicted')
        self.assertEqual(conflict_claims[0]['credibility']['verdict_label'], '检出确定性反证冲突')
        self.assertGreater(len(conflict_claims[0]['evidence_buckets']['contradictory_evidence']), 0)
        self.assertEqual(conflict_claims[0]['human_confirmation_status'], 'pending_author')

    def test_insufficient_evidence_exact_verdict_when_evidence_absent(self) -> None:
        bare_doc = {
            'manuscript': {
                'title': 'Unverified Quantitative Prose Without Tables or CSV',
                'claim_scope': 'local',
                'paragraphs': [
                    {'id': 'H1', 'kind': 'heading', 'level': 1, 'text': 'Results'},
                    {
                        'id': 'P1',
                        'text': 'Our model achieves 94.2% precision on an internal benchmark.',
                    },
                    {
                        'id': 'P2',
                        'text': 'Prior work R1 explored similar formulations in related settings.',
                    },
                ],
            },
            'experiment': {'train_ids': [], 'test_rows': [], 'sites': []},
            'references': [
                {
                    'id': 'R1',
                    'title': 'Related Study Metadata Only',
                    'year': 2022,
                    'doi': '10.1000/meta2022',
                    'paragraph_id': 'P2',
                    'access': 'metadata-only',
                }
            ],
        }
        res = analyze_evidence_intelligence(bare_doc)
        self.assertTrue(res['claims'])

        p1_claims = [c for c in res['claims'] if c['paragraph_id'] == 'P1']
        self.assertTrue(p1_claims)
        c1 = p1_claims[0]
        # Zero counterevidence MUST NOT yield verified/passed!
        self.assertEqual(c1['evidence_buckets']['contradictory_evidence'], [])
        self.assertEqual(c1['evidence_buckets']['direct_evidence'], [])
        self.assertGreater(len(c1['evidence_buckets']['missing_evidence']), 0)
        self.assertEqual(c1['credibility']['level'], 'insufficient_evidence')
        self.assertEqual(c1['credibility']['verdict_label'], INSUFFICIENT_VERDICT_LABEL)
        self.assertEqual(c1['credibility']['verdict_label'], '证据不足，暂不能确认')
        self.assertFalse(c1['credibility']['has_counterevidence'])
        self.assertTrue(c1['credibility']['requires_human_confirmation'])
        self.assertEqual(c1['human_confirmation_status'], 'pending_author')

        # Metadata-only citation claim is also insufficient_evidence, never verified_deterministic
        p2_claims = [c for c in res['claims'] if c['paragraph_id'] == 'P2']
        self.assertTrue(p2_claims)
        self.assertEqual(p2_claims[0]['credibility']['level'], 'insufficient_evidence')
        self.assertEqual(p2_claims[0]['credibility']['verdict_label'], '证据不足，暂不能确认')

    def test_deterministic_vs_heuristic_and_model_never_promoted_to_fact(self) -> None:
        doc = _build_rich_manuscript()
        rev = review(copy.deepcopy(doc))
        # Inject an explicit semantic/model candidate anchored to P_EXP
        rev['semantic'] = {
            'findings': [
                {
                    'id': 'SEM-001',
                    'paragraph_id': 'P_EXP',
                    'title': 'Model candidate: clarify baseline hyperparameters',
                    'quote': 'We evaluate all baselines on the large test subset',
                    'reason': 'Model suggests adding baseline tuning budget.',
                }
            ]
        }

        def _forbid(*_args, **_kwargs):
            raise AssertionError('V6 evidence engine must NEVER make network or LLM calls!')

        with mock.patch.object(urllib.request, 'urlopen', side_effect=_forbid), \
             mock.patch.object(socket, 'create_connection', side_effect=_forbid):
            res = analyze_evidence_intelligence(doc, rev)

        methods = {c['verification_method'] for c in res['claims']}
        self.assertIn('deterministic_rule', methods)
        self.assertTrue(methods & {'heuristic_scan', 'hybrid'})

        exp_claims = [c for c in res['claims'] if c['paragraph_id'] == 'P_EXP']
        self.assertTrue(exp_claims)
        exp_clm = exp_claims[0]
        self.assertEqual(exp_clm['model_involvement'], 'model_candidate_unverified')
        # Model candidate stays strictly in unverified_evidence, NEVER in direct_evidence
        self.assertTrue(
            any(ev['provenance'] == 'model_inference' for ev in exp_clm['evidence_buckets']['unverified_evidence'])
        )
        self.assertFalse(
            any(ev['provenance'] == 'model_inference' for ev in exp_clm['evidence_buckets']['direct_evidence'])
        )
        # Non-model claims report none_offline
        other_claims = [c for c in res['claims'] if c['paragraph_id'] == 'P_RES_OK']
        self.assertEqual(other_claims[0]['model_involvement'], 'none_offline')

    def test_twelve_node_type_graph_integrity_and_zero_invented_nodes(self) -> None:
        prev_doc = _build_rich_manuscript()
        prev_rev = review(copy.deepcopy(prev_doc))

        # Create revised doc with Table 1 value updated so revision + invalidation nodes populate genuinely
        curr_doc = copy.deepcopy(prev_doc)
        for p in curr_doc['manuscript']['paragraphs']:
            if p['id'] == 'T1':
                p['text'] = p['text'].replace('88.1', '90.0')
        curr_rev = review(copy.deepcopy(curr_doc))

        rebuttal = [
            {
                'id': 'REB-1',
                'finding_id': 'ledger.table_conflict.accuracy.test.altnet',
                'paragraph_ids': ['P_RES_CONFLICT', 'T1'],
                'reviewer_comment': 'AltNet accuracy differs between text (92.4%) and Table 1 (88.1%).',
                'response': 'In Table 1 (T1), AltNet is currently reported as 88.1% and will be checked.',
                'cited_values': ['88.1'],
            }
        ]

        res = analyze_evidence_intelligence(
            curr_doc,
            curr_rev,
            previous_document=prev_doc,
            previous_review=prev_rev,
            rebuttal=rebuttal,
        )

        kg = res['knowledge_graph']
        self.assertEqual(tuple(kg['node_types']), GRAPH_NODE_TYPES)
        self.assertEqual(len(GRAPH_NODE_TYPES), 12)
        _assert_graph_zero_invented_edges(self, kg)

        # ALL 12 node types are genuinely populated when real data exists
        present_types = set(kg['stats']['node_types_present'])
        self.assertEqual(present_types, set(GRAPH_NODE_TYPES))

        # Automatic invalidation_report attached and affected graph nodes flagged invalidated=True
        self.assertIsNotNone(res['invalidation_report'])
        self.assertGreater(res['invalidation_report']['summary']['total_invalidations'], 0)
        self.assertGreater(kg['stats']['invalidated_count'], 0)
        t1_node = next(n for n in kg['nodes'] if n['id'] == 'table:T1')
        self.assertTrue(t1_node['invalidated'])

        # Minimal doc with NO references, figures, revision, or rebuttal -> ZERO fabricated nodes of those types
        minimal_doc = {
            'manuscript': {
                'title': 'Minimal Plain Prose',
                'claim_scope': 'local',
                'paragraphs': [
                    {'id': 'P1', 'text': 'Our model obtains 81.0% accuracy on a small corpus.'},
                ],
            },
            'experiment': {'train_ids': [], 'test_rows': [], 'sites': []},
            'references': [],
        }
        min_res = analyze_evidence_intelligence(minimal_doc)
        min_kg = min_res['knowledge_graph']
        _assert_graph_zero_invented_edges(self, min_kg)
        for absent_type in ('citation', 'figure', 'table', 'revision', 'reviewer_comment'):
            self.assertEqual(min_kg['stats']['counts_by_type'][absent_type], 0)

    def test_all_eight_cross_version_invalidation_types_and_zero_false_positives(self) -> None:
        prev_doc = _build_rich_manuscript()
        prev_rev = review(copy.deepcopy(prev_doc))

        # 0. Identical documents -> 0 invalidations (zero false positives)
        same_rep = detect_evidence_invalidation(prev_doc, prev_rev, copy.deepcopy(prev_doc), copy.deepcopy(prev_rev))
        self.assertEqual(same_rep['schema_version'], INVALIDATION_SCHEMA)
        self.assertEqual(same_rep['summary']['total_invalidations'], 0)
        self.assertEqual(same_rep['invalidated_items'], [])

        # Construct a revised document triggering ALL 8 invalidation types deterministically:
        curr_doc = copy.deepcopy(prev_doc)
        # (2) scope_changed: manuscript claim_scope global -> local + qualifier change in P_EXP
        curr_doc['manuscript']['claim_scope'] = 'local'

        new_paras = []
        moved_method_para = None
        for p in curr_doc['manuscript']['paragraphs']:
            pid = p['id']
            if pid == 'P_RES_OK':
                # (1) claim_deleted + (7) locator_broken (remove paragraph entirely)
                continue
            if pid == 'P_METHOD':
                # (6) section_moved: move P_METHOD from Methods section into Appendix section
                moved_method_para = copy.deepcopy(p)
                continue
            if pid == 'P_EXP':
                # (2) scope_changed (large/all/significant -> small/partial/non-significant)
                # + (5) citation_replaced (\cite{smith2020} -> \cite{jones2024})
                p['text'] = 'On the small partial subset, baselines are compared in Figure 1 with non-significant gains \\cite{jones2024}.'
            elif pid == 'F1':
                # (4) table_or_figure_changed (figure caption altered)
                p['text'] = 'Figure 1: Updated ablation loss curve on CIFAR-100.'
            elif pid == 'P_RES_CONFLICT':
                # (3) value_changed (92.4% -> 89.5%) + (7) locator_broken (source_path + quote changed)
                p['text'] = 'On the same benchmark, AltNet reaches 89.5% test accuracy in our run.'
                p['source_path'] = 'sections/results_v2.tex'
                p['source_ranges'] = [{'source_path': 'sections/results_v2.tex', 'line_start': 35, 'line_end': 36}]
            elif pid == 'T1':
                # (3) value_changed + (4) table_or_figure_changed (cell 88.1 -> 89.5)
                p = _make_table_paragraph(
                    'T1',
                    '1',
                    'CIFAR-10 Test Accuracy (%) — Revised',
                    [
                        ['Method', 'Test accuracy'],
                        ['ResNet-18', '75'],
                        ['AltNet', '89.5'],
                    ],
                    source_path='sections/results.tex',
                    line_start=40,
                )
            new_paras.append(p)
        if moved_method_para is not None:
            new_paras.append(moved_method_para)
        curr_doc['manuscript']['paragraphs'] = new_paras

        # (5) citation_replaced in structured references (DOI + year changed)
        curr_doc['references'][0]['doi'] = '10.1000/jones2024'
        curr_doc['references'][0]['year'] = 2024

        # (8) rebuttal_stale: rebuttal cites old values / quotes / deleted paragraph
        rebuttal = [
            {
                'id': 'REB-STALE-1',
                'finding_id': 'ledger.table_conflict.accuracy.test.altnet',
                'paragraph_ids': ['P_RES_CONFLICT', 'T1'],
                'response': 'We confirmed Table 1 reports "AltNet | 88.1" and paragraph P_RES_CONFLICT states 92.4%.',
                'quoted_text': 'AltNet | 88.1',
                'cited_values': ['88.1', '92.4'],
            },
            {
                'id': 'REB-STALE-2',
                'paragraph_ids': ['P_RES_OK'],
                'response': 'Paragraph P_RES_OK reports 75% accuracy matching Table 1.',
                'cited_values': ['75%'],
            },
        ]

        curr_rev = review(copy.deepcopy(curr_doc))
        report = detect_evidence_invalidation(prev_doc, prev_rev, curr_doc, current_review=curr_rev, rebuttal=rebuttal)

        self.assertTrue(report['ok'])
        self.assertFalse(report['llm_called'])
        self.assertFalse(report['network_called'])

        detected_types = set(report['summary']['types_detected'])
        for expected_type in INVALIDATION_TYPES:
            self.assertIn(
                expected_type,
                detected_types,
                f'Expected invalidation type {expected_type} not detected; got {sorted(detected_types)}',
            )

        self.assertEqual(report['affected_rebuttal_count'], 2)
        self.assertEqual(report['affected_rebuttal_indices'], [0, 1])
        self.assertTrue(report['affected_claim_ids'])
        self.assertTrue(report['affected_finding_ids'])

        for item in report['invalidated_items']:
            for field in REQUIRED_INVALIDATION_FIELDS:
                self.assertIn(field, item)
            self.assertIn(item['invalidation_type'], INVALIDATION_TYPES)
            self.assertFalse(item['targeted_recheck_payload']['auto_close_allowed'])

    def test_paragraph_level_scope_and_inline_citation_invalidations_independently(self) -> None:
        base_doc = {
            'manuscript': {
                'title': 'Isolated Scope and Inline Citation Test',
                'claim_scope': 'local',
                'paragraphs': [
                    {'id': 'H1', 'kind': 'heading', 'level': 1, 'text': 'Experiments'},
                    {
                        'id': 'P1',
                        'text': 'We evaluate on the large benchmark across all domains with statistically significant improvements \\cite{alpha2021}.',
                    },
                ],
            },
            'experiment': {'train_ids': [], 'test_rows': [], 'sites': ['local-A']},
            'references': [],
        }
        edited_doc = copy.deepcopy(base_doc)
        edited_doc['manuscript']['paragraphs'][1]['text'] = (
            'We evaluate on a small subset with non-significant improvements \\cite{beta2024}.'
        )
        rep = detect_evidence_invalidation(base_doc, None, edited_doc, None)
        types = set(rep['summary']['types_detected'])
        self.assertIn('scope_changed', types)
        self.assertIn('citation_replaced', types)
        self.assertEqual(rep['affected_rebuttal_count'], 0)

    def test_qasper_real_mutated_to_repaired_transition_and_demo(self) -> None:
        # 1. QASPER mutated: AuditProbe (PG1-P49) is contradicted; LED-base (PG1-T3, unverified) is insufficient_evidence
        mut_intel = analyze_evidence_intelligence(self.qasper_mutated, self.qasper_mutated_review)
        p49_mut = next(c for c in mut_intel['claims'] if c['paragraph_id'] == 'PG1-P49')
        self.assertEqual(p49_mut['credibility']['level'], 'contradicted')
        self.assertEqual(p49_mut['credibility']['verdict_label'], '检出确定性反证冲突')
        self.assertGreater(len(p49_mut['evidence_buckets']['contradictory_evidence']), 0)

        t3_mut = next(c for c in mut_intel['claims'] if c['paragraph_id'] == 'PG1-T3')
        self.assertEqual(t3_mut['credibility']['level'], 'insufficient_evidence')
        self.assertEqual(t3_mut['credibility']['verdict_label'], INSUFFICIENT_VERDICT_LABEL)
        self.assertEqual(t3_mut['evidence_buckets']['contradictory_evidence'], [])

        # 2. QASPER repaired with previous_document=mutated: PG1-P49 transitions to verified_deterministic
        rep_intel = analyze_evidence_intelligence(
            self.qasper_repaired,
            self.qasper_repaired_review,
            previous_document=self.qasper_mutated,
            previous_review=self.qasper_mutated_review,
        )
        p49_rep = next(c for c in rep_intel['claims'] if c['paragraph_id'] == 'PG1-P49')
        self.assertEqual(p49_rep['credibility']['level'], 'verified_deterministic')
        self.assertEqual(p49_rep['credibility']['verdict_label'], '确定性规则核验支持')
        self.assertGreater(len(p49_rep['evidence_buckets']['direct_evidence']), 0)

        self.assertIsNotNone(rep_intel['invalidation_report'])
        inv_types = set(rep_intel['invalidation_report']['summary']['types_detected'])
        for expected in ('value_changed', 'table_or_figure_changed', 'locator_broken'):
            self.assertIn(expected, inv_types)

        # 3. Built-in one-click QASPER invalidation demo
        demo_report = run_qasper_invalidation_demo()
        self.assertEqual(demo_report['mode'], 'qasper_demo')
        self.assertFalse(demo_report['llm_called'])
        self.assertFalse(demo_report['network_called'])
        demo_types = set(demo_report['summary']['types_detected'])
        for expected in ('value_changed', 'table_or_figure_changed', 'locator_broken', 'rebuttal_stale'):
            self.assertIn(expected, demo_types)
        self.assertEqual(demo_report['affected_rebuttal_count'], 1)
        self.assertIn('ledger.table_conflict.accuracy.test.auditprobe', demo_report['affected_finding_ids'])

    def test_v6_frontend_js_syntax_contract_and_design_system_rules(self) -> None:
        self.assertTrue(V6_JS_PATH.is_file(), f'Missing {V6_JS_PATH}')
        js = V6_JS_PATH.read_text(encoding='utf-8')

        for token in (
            'window.lunhengV6EvidenceIntel',
            'refresh',
            'runInvalidationDemo',
            '/api/v6/evidence-intelligence',
            '/api/v6/evidence-invalidation',
            'v6-evidence-intel-panel',
            'v5-consistency-panel',
            '证据不足，暂不能确认',
            '证据可信度与五类证据桶',
            '交互式科研知识图谱（12 类节点）',
            '跨版本证据失效检测',
            '一键演示 QASPER 修订证据失效对比',
            '发起定向复核',
            'inFlightKey',
        ):
            self.assertIn(token, js, f'Missing expected V6 JS contract token: {token}')

        # Extract injected <style> CSS block and enforce strict V5/V6 design system invariants
        style_match = re.search(r'style\.textContent\s*=\s*`(.*?)`;', js, flags=re.S)
        self.assertIsNotNone(style_match, 'Missing scoped style.textContent block in v6_evidence_intel.js')
        css = re.sub(r'/\*.*?\*/', '', style_match.group(1), flags=re.S)

        self.assertNotRegex(
            css,
            r'border-(?:left|inline-start)(?:-color|-style|-width)?\s*:',
            'v6_evidence_intel.js CSS must NEVER use border-left or border-inline-start',
        )
        self.assertNotRegex(
            css,
            r'box-shadow\s*:[^;]*inset\s+[1-9][^;]*0\s+0',
            'v6_evidence_intel.js CSS must NEVER simulate left-edge stripes via inset box-shadow',
        )
        self.assertNotRegex(
            css,
            r'(?:font|font-weight)\s*:\s*(?:[^;{}]*?\s)?(?:650|700|800|900|bold|bolder)\b',
            'v6_evidence_intel.js CSS must NEVER use font-weight > 600',
        )
        self.assertNotRegex(
            css,
            r'letter-spacing\s*:\s*-',
            'v6_evidence_intel.js CSS must NEVER use negative letter-spacing',
        )
        self.assertNotRegex(
            css,
            r'(?:color|background|border-color|fill|stroke)\s*:[^;]*#[0-9a-fA-F]{3,8}\b',
            'v6_evidence_intel.js CSS must use tokens.css variables only (no hardcoded hex colors)',
        )
        self.assertNotRegex(
            css,
            r'\brgba?\s*\(',
            'v6_evidence_intel.js CSS must use tokens.css variables only (no hardcoded rgb/rgba)',
        )
        self.assertNotIn('999px', css)

        node = shutil.which('node')
        if node:
            proc = subprocess.run(
                [node, '--check', str(V6_JS_PATH)],
                capture_output=True,
                text=True,
                timeout=15,
            )
            self.assertEqual(proc.returncode, 0, f'node --check failed:\n{proc.stderr}')

    def test_invalid_inputs_raise_value_error(self) -> None:
        with self.assertRaises(ValueError):
            analyze_evidence_intelligence({'bad': True})
        with self.assertRaises(ValueError):
            detect_evidence_invalidation({'bad': True}, None, _build_rich_manuscript())
        with self.assertRaises(ValueError):
            detect_evidence_invalidation(_build_rich_manuscript(), None, {'bad': True})


if __name__ == '__main__':
    unittest.main()
