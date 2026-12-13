# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Unit tests for deterministic point-by-point rebuttal letter & diff composer."""
from __future__ import annotations

import unittest

from prototype.closure_evidence import build_closure_evidence
from prototype.engine import rebuttal, review, sample_input, sample_revision
from prototype.rebuttal_composer import PENDING_VERIFICATION_TAG, compose_rebuttal_letter


def _rich_fixture():
    doc = {
        'manuscript': {
            'title': 'AuditProbe: Robust Verification of 100% Metrics & Tables',
            'claim_scope': 'local',
            'paragraphs': [
                {
                    'id': 'P1',
                    'text': 'Our model achieves 91.4% test accuracy on the held-out split.',
                    'locator': {
                        'kind': 'tex-lines',
                        'source_path': 'sections/abstract.tex',
                        'line_start': 12,
                        'line_end': 14,
                    },
                },
                {
                    'id': 'P2',
                    'text': 'Training and test partitions contain 2 overlapping sample IDs (S007, S008).',
                    'locator': {
                        'kind': 'tex-lines',
                        'source_path': 'sections/method.tex',
                        'line_start': 41,
                        'line_end': 45,
                    },
                },
                {
                    'id': 'T1',
                    'kind': 'table',
                    'text': 'Table 1: Main results\nMethod | Accuracy (%)\nAuditProbe | 91.4',
                    'table': {
                        'number': '1',
                        'label': 'tab:main',
                        'header_rows': 2,
                        'label_columns': 1,
                        'cells': [
                            [[0, 21], [0, 21]],
                            [[22, 28], [31, 43]],
                            [[44, 54], [57, 61]],
                        ],
                    },
                },
            ],
        },
        'experiment': {
            'train_ids': ['S001', 'S007'],
            'test_rows': [{'id': 'S007', 'y_true': 1, 'y_pred': 1}],
            'reported_accuracy': 0.914,
            'sites': ['site-A'],
        },
        'references': [
            {
                'id': 'R1',
                'title': 'Foundational Benchmark Study',
                'doi': '10.1000/test.001',
                'paragraph_id': 'P2',
            }
        ],
    }

    rev = {
        'version': 2,
        'input_hash': 'a' * 64,
        'integrity': {'chain_head': 'b' * 64},
        'findings': [
            {
                'id': 'ledger.metric_conflict.accuracy.test',
                'role': 'ledger',
                'status': 'resolved',
                'severity': 'high',
                'title': '摘要与表 1 准确率不一致',
                'detail': '原摘要写作 92.4%，表 1 写作 91.4%。',
                'resolution': '修订后摘要已更新为 91.4%，与表 1 通过同一确定性检查。',
                'action': '核对摘要与表 1 数值并统一。',
                'anchors': [
                    {
                        'kind': 'span',
                        'ref': 'P1',
                        'paragraph_id': 'P1',
                        'quote': '91.4%',
                        'source_path': 'sections/abstract.tex',
                        'source_line_start': 12,
                        'source_line_end': 14,
                    },
                    {
                        'kind': 'span',
                        'ref': 'T1',
                        'paragraph_id': 'T1',
                        'quote': '91.4',
                        'start': 57,
                        'end': 61,
                        'table_id': 'tab:main',
                        'cell': 'AuditProbe / Accuracy (%)',
                    },
                ],
            },
            {
                'id': 'data.leakage',
                'role': 'data',
                'status': 'confirmed',
                'severity': 'high',
                'title': '训练集与测试集存在样本交集',
                'detail': '检测到 S007、S008 同时出现在训练与测试集合。',
                'action': '去除重叠样本后重新划分并复算全部指标。',
                'anchors': [
                    {
                        'kind': 'paragraph',
                        'ref': 'P2',
                        'paragraph_id': 'P2',
                        'quote': '2 overlapping sample IDs (S007, S008)',
                        'source_path': 'sections/method.tex',
                        'source_lines': [41, 45],
                    }
                ],
            },
            {
                'id': 'references.R1',
                'role': 'references',
                'status': 'needs_verification',
                'severity': 'medium',
                'title': '引文 R1 支持关系待全文核验',
                'detail': '仅提供元数据，未核验全文是否支持正文主张。',
                'action': '补充可核查原文页码与逐字引文。',
                'anchors': [
                    {
                        'kind': 'reference',
                        'ref': 'R1',
                        'label': 'R1',
                    }
                ],
            },
            {
                'id': 'scope.note_only',
                'role': 'scope',
                'status': 'dismissed',
                'severity': 'low',
                'title': '作者标注为背景说明项',
                'detail': '作者在初筛中标记忽略，需编辑部知悉。',
                'action': '在正文中补充适用边界说明。',
                'anchors': [
                    {
                        # Duplicate of E1 to verify deterministic deduplication
                        'kind': 'span',
                        'ref': 'P1',
                        'paragraph_id': 'P1',
                        'quote': '91.4%',
                        'source_path': 'sections/abstract.tex',
                        'source_line_start': 12,
                        'source_line_end': 14,
                    }
                ],
            },
        ],
        'revision_summary': {
            'changes': [
                {
                    'finding_id': 'ledger.metric_conflict.accuracy.test',
                    'status_transition': 'confirmed -> resolved',
                    'location': 'sections/abstract.tex:L12-14',
                    'paragraph_id': 'P1',
                    'before_excerpt': 'Our model achieves 92.4% test accuracy on the held-out split.',
                    'after_excerpt': 'Our model achieves 91.4% test accuracy on the held-out split.',
                }
            ]
        },
    }
    return rev, doc


class RebuttalComposerTests(unittest.TestCase):
    def test_academic_zh_style_structure_anchors_diffs_and_honesty(self):
        rev, doc = _rich_fixture()
        result = compose_rebuttal_letter(
            rev,
            doc,
            author_note='已优先核对摘要数值，数据泄漏项将在复算后补充。',
            style='academic_zh',
        )

        self.assertTrue(result['ok'])
        self.assertEqual(result['style'], 'academic_zh')
        self.assertTrue(result['filename'].endswith('-zh.md'))
        self.assertEqual(result['mime_type'], 'text/markdown; charset=utf-8')

        summary = result['summary']
        self.assertEqual(summary['total'], 4)
        self.assertEqual(summary['resolved'], 1)
        self.assertEqual(summary['confirmed'], 1)
        self.assertEqual(summary['needs_verification'], 1)
        self.assertEqual(summary['dismissed'], 1)
        # E1 (P1 91.4%), E2 (T1 91.4), E3 (P2 leakage), E4 (R1); duplicate E1 is deduplicated
        self.assertEqual(summary['anchors_count'], 4)

        content = result['content']
        self.assertIn('[E1]', content)
        self.assertIn('[E2]', content)
        self.assertIn('[E3]', content)
        self.assertIn('[E4]', content)
        self.assertIn('sections/abstract.tex:L12-14', content)
        self.assertIn('tab:main', content)
        self.assertIn('AuditProbe / Accuracy (%)', content)
        self.assertIn('92.4%', content)
        self.assertIn('91.4%', content)
        self.assertIn('已优先核对摘要数值', content)
        self.assertIn(PENDING_VERIFICATION_TAG, content)
        self.assertIn(PENDING_VERIFICATION_TAG, result['honesty_notice'])

        # Verify diff_items structure
        self.assertEqual(len(result['diff_items']), 1)
        diff = result['diff_items'][0]
        self.assertEqual(diff['finding_id'], 'ledger.metric_conflict.accuracy.test')
        self.assertEqual(diff['status_transition'], 'confirmed -> resolved')
        self.assertIn('92.4%', diff['before_excerpt'])
        self.assertIn('91.4%', diff['after_excerpt'])

        # Deduplication: dismissed item reuses E1
        dismissed_item = next(x for x in result['items'] if x['finding_id'] == 'scope.note_only')
        self.assertEqual(dismissed_item['citation_ids'], ['E1'])

    def test_academic_en_style_output(self):
        rev, doc = _rich_fixture()
        result = compose_rebuttal_letter(
            rev,
            doc,
            author_note='We updated the abstract accuracy to match Table 1.',
            style='academic_en',
        )
        self.assertTrue(result['ok'])
        self.assertEqual(result['style'], 'academic_en')
        self.assertTrue(result['filename'].endswith('-en.md'))
        self.assertEqual(result['mime_type'], 'text/markdown; charset=utf-8')
        content = result['content']
        self.assertIn('Dear Editor and Reviewers,', content)
        self.assertIn('Point-by-Point Response', content)
        self.assertIn('## 1. Items Resolved in Targeted Re-Review', content)
        self.assertIn('## 2. Confirmed Open Issues', content)
        self.assertIn('## 3. Items Requiring Further Verification', content)
        self.assertIn('## Before -> After Revision Summary', content)
        self.assertIn('## Verbatim Evidence Anchor Index', content)
        self.assertIn(PENDING_VERIFICATION_TAG, content)
        self.assertIn('We updated the abstract accuracy to match Table 1.', content)

    def test_latex_style_uses_subsection_quote_and_escapes_special_chars(self):
        rev, doc = _rich_fixture()
        result = compose_rebuttal_letter(
            rev,
            doc,
            author_note='Checked 100% of Table_1 & $alpha$ #1 ~ ^ \\path.',
            style='latex',
        )
        self.assertTrue(result['ok'])
        self.assertEqual(result['style'], 'latex')
        self.assertTrue(result['filename'].endswith('.tex'))
        self.assertEqual(result['mime_type'], 'application/x-tex; charset=utf-8')
        content = result['content']
        self.assertIn(r'\subsection*{', content)
        self.assertIn(r'\begin{quote}', content)
        self.assertIn(r'\end{quote}', content)
        self.assertIn(r'\textbf{[E1]}', content)
        # Escaped LaTeX special characters
        self.assertIn(r'100\%', content)
        self.assertIn(r'Table\_1', content)
        self.assertIn(r'\&', content)
        self.assertIn(r'\$alpha\$', content)
        self.assertIn(r'\#1', content)
        self.assertIn(r'\textasciitilde{}', content)
        self.assertIn(r'\textasciicircum{}', content)
        self.assertIn(r'\textbackslash{}path', content)
        self.assertIn(PENDING_VERIFICATION_TAG, content)

    def test_epistemic_honesty_boundary_never_marks_unresolved_as_resolved(self):
        rev = {
            'version': 1,
            'findings': [
                {
                    'id': 'data.leakage',
                    'role': 'data',
                    'status': 'confirmed',
                    'severity': 'high',
                    'title': 'Train/test overlap',
                    'detail': 'S007 appears in both splits.',
                    'resolution': 'INJECTED_FAKE_RESOLUTION',  # must be ignored for unresolved item
                    'anchors': [{'paragraph_id': 'P2', 'quote': 'split'}],
                },
                {
                    'id': 'references.R1',
                    'role': 'references',
                    'status': 'unverified',
                    'severity': 'medium',
                    'title': 'Unverified citation',
                    'detail': 'Metadata only.',
                    'anchors': [{'kind': 'reference', 'ref': 'R1'}],
                },
                {
                    'id': 'custom.unknown',
                    'role': 'scope',
                    'status': 'custom_open',
                    'severity': 'low',
                    'title': 'Custom status item',
                    'detail': 'Needs manual review.',
                    'anchors': [],
                },
            ],
        }

        for style in ('academic_zh', 'academic_en', 'latex'):
            res = compose_rebuttal_letter(
                rev,
                author_note='Please accept our paper immediately.',
                style=style,
            )
            self.assertEqual(res['summary']['resolved'], 0)
            self.assertEqual(res['summary']['confirmed'], 1)
            self.assertEqual(res['summary']['needs_verification'], 1)
            self.assertEqual(res['summary']['other'], 1)
            for item in res['items']:
                self.assertEqual(item['verification_label'], PENDING_VERIFICATION_TAG)
                self.assertEqual(item['resolution'], '')
            self.assertNotIn('INJECTED_FAKE_RESOLUTION', res['content'])
            self.assertNotIn('已通过定向复核的修订事项', res['content'])
            self.assertNotIn('Items Resolved in Targeted Re-Review', res['content'])
            self.assertIn(PENDING_VERIFICATION_TAG, res['content'])

    def test_real_engine_review_and_rebuttal_closure_evidence_diff_extraction(self):
        doc1 = sample_input()
        rev1 = review(doc1)
        doc2 = sample_revision()
        rev2 = rebuttal(rev1, doc2, response='已移除重叠样本、更正准确率为 75%，并限定适用范围。')
        closure = build_closure_evidence(rev2, [rev1])

        result = compose_rebuttal_letter(rev2, doc2, revision=closure, style='academic_zh')
        self.assertTrue(result['ok'])
        self.assertEqual(result['summary']['resolved'], 3)
        self.assertEqual(result['summary']['confirmed'], 0)
        # R1 remains unverified -> mapped to needs_verification
        self.assertEqual(result['summary']['needs_verification'], 1)
        self.assertGreater(result['summary']['anchors_count'], 0)
        self.assertGreater(len(result['diff_items']), 0)
        # Check at least one real before/after diff was extracted (e.g., 95% -> 75% or paragraph P2/P3)
        diff_blob = ' '.join(f"{d['before_excerpt']} => {d['after_excerpt']}" for d in result['diff_items'])
        self.assertIn('95%', diff_blob)
        self.assertIn('75%', diff_blob)
        # R1 must stay tagged pending verification
        r1 = next(x for x in result['items'] if x['finding_id'] == 'references.R1')
        self.assertEqual(r1['status_bucket'], 'needs_verification')
        self.assertEqual(r1['verification_label'], PENDING_VERIFICATION_TAG)

        # Also test passing revision={'history': [rev1]} directly
        result_from_history = compose_rebuttal_letter(rev2, doc2, revision={'history': [rev1]}, style='academic_en')
        self.assertEqual(len(result_from_history['diff_items']), len(result['diff_items']))

        # Also test passing revision={'previous_review': rev1}
        result_from_prev = compose_rebuttal_letter(rev2, doc2, revision={'previous_review': rev1}, style='latex')
        self.assertGreater(len(result_from_prev['diff_items']), 0)
        self.assertTrue(any(d['status_transition'] == 'confirmed -> resolved' for d in result_from_prev['diff_items']))

    def test_table_cell_auto_detection_from_offsets(self):
        _, doc = _rich_fixture()
        rev = {
            'version': 1,
            'findings': [
                {
                    'id': 'ledger.table_check',
                    'role': 'ledger',
                    'status': 'confirmed',
                    'title': 'Table value check',
                    'detail': 'Table cell value checked.',
                    'anchors': [
                        {
                            'kind': 'span',
                            'ref': 'T1',
                            'paragraph_id': 'T1',
                            'quote': '91.4',
                            'start': 57,
                            'end': 61,
                        }
                    ],
                }
            ],
        }
        res = compose_rebuttal_letter(rev, doc, style='academic_en')
        cit = res['items'][0]['citations'][0]
        self.assertEqual(cit['table_id'], 'tab:main')
        self.assertEqual(cit['cell'], 'R3C2')
        self.assertIn('tab:main', res['content'])
        self.assertIn('R3C2', res['content'])

    def test_empty_review_edge_case(self):
        for empty_review in ({}, {'version': 1, 'findings': []}):
            for style in ('academic_zh', 'academic_en', 'latex'):
                res = compose_rebuttal_letter(empty_review, None, style=style)
                self.assertTrue(res['ok'])
                self.assertEqual(res['summary']['total'], 0)
                self.assertEqual(res['summary']['resolved'], 0)
                self.assertEqual(res['summary']['confirmed'], 0)
                self.assertEqual(res['summary']['needs_verification'], 0)
                self.assertEqual(res['summary']['anchors_count'], 0)
                self.assertEqual(res['items'], [])
                self.assertEqual(res['diff_items'], [])
                self.assertTrue(res['content'].strip())
                self.assertTrue(res['honesty_notice'].strip())

    def test_determinism_and_validation(self):
        rev, doc = _rich_fixture()
        a = compose_rebuttal_letter(rev, doc, style='academic_zh')
        b = compose_rebuttal_letter(rev, doc, style='academic_zh')
        self.assertEqual(a, b)

        with self.assertRaises(ValueError):
            compose_rebuttal_letter(rev, doc, style='docx')
        with self.assertRaises(ValueError):
            compose_rebuttal_letter('not-a-dict')  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            compose_rebuttal_letter(rev, document='bad')  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            compose_rebuttal_letter(rev, revision='bad')  # type: ignore[arg-type]

    def test_qasper_real_fixture_multifile_latex_anchors_and_closure(self):
        from prototype.ecosystem_telemetry import BUILT_IN_FIXTURES, load_built_in_fixture

        mutated_path = BUILT_IN_FIXTURES['qasper_mutated']['path']
        repaired_path = BUILT_IN_FIXTURES['qasper_repaired']['path']
        if not mutated_path.is_file() or not repaired_path.is_file():
            self.skipTest('QASPER built-in fixtures not present in this checkout')

        doc1 = load_built_in_fixture('qasper_mutated')['document']
        doc2 = load_built_in_fixture('qasper_repaired')['document']
        rev1 = review(doc1)
        rev2 = rebuttal(rev1, doc2, response='Aligned AuditProbe abstract accuracy with Table 1.')
        closure = build_closure_evidence(rev2, [rev1])

        res = compose_rebuttal_letter(rev2, doc2, revision=closure, style='academic_en')
        self.assertTrue(res['ok'])
        self.assertGreaterEqual(res['summary']['resolved'], 1)
        self.assertGreater(res['summary']['anchors_count'], 0)
        self.assertGreater(len(res['diff_items']), 0)
        # Ensure real LaTeX source_path and line numbers were extracted
        self.assertTrue(any(a.get('source_path') for a in res['anchors']))
        self.assertTrue(any(a.get('source_lines') for a in res['anchors']))

    def test_frontend_assets_meet_design_and_accessibility_invariants(self):
        from pathlib import Path
        import re

        web_dir = Path(__file__).resolve().parents[1] / 'web'
        css_text = (web_dir / 'studio_v3.css').read_text(encoding='utf-8')
        js_text = (web_dir / 'rebuttal_studio.js').read_text(encoding='utf-8')

        # Strip comments before inspecting CSS rules
        css_code = re.sub(r'/\*.*?\*/', '', css_text, flags=re.S)
        self.assertNotRegex(
            css_code,
            r'(?:^|[;{]\s*)(border-(?:left|inline-start)(?:-color|-style|-width)?\s*:|box-shadow:[^;]*inset\s+[1-9][^;]*0\s+0)',
            'studio_v3.css must not use border-left, border-inline-start, or left-edge inset stripe',
        )
        self.assertNotRegex(
            css_code,
            r'(?:font|font-weight)\s*:\s*(?:[^;{}]*?\s)?(?:650|700|800|900|bold|bolder)\b',
            'studio_v3.css must not use heavy synthesized font weights',
        )
        self.assertNotRegex(css_code, r'letter-spacing\s*:\s*-', 'studio_v3.css must not use negative tracking')
        self.assertNotRegex(
            css_code,
            r'(?i)(?:color|background|fill|stroke)\s*:\s*#[0-9a-f]{3,8}\b',
            'studio_v3.css must use CSS tokens instead of bare hex colors',
        )
        self.assertIn('var(--surface', css_code)
        self.assertIn('var(--text', css_code)
        self.assertIn('var(--accent', css_code)

        for token in (
            'window.lunhengRebuttalStudio',
            'window.lunhengJudgeTour',
            'open-rebuttal-studio',
            'rebuttal-studio-modal',
            'open-judge-tour',
            'judge-tour-card',
            '/api/rebuttal-draft',
            'academic_zh',
            'academic_en',
            'latex',
            'Escape',
        ):
            self.assertIn(token, js_text)



if __name__ == '__main__':
    unittest.main()
