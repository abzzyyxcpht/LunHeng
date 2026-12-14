# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Unit tests for the In-Memory Sandbox Patch Workbench (`prototype.patch_workbench`)."""
from __future__ import annotations

import copy
import unittest
from pathlib import Path

from prototype.engine import digest, review, sample_input
from prototype.ingest import ingest_document
from prototype.patch_workbench import (
    HONESTY_NOTICE,
    run_sandbox_patch_recheck,
    suggest_quick_edits,
)

REAL_SOURCES = Path(__file__).resolve().parents[1] / 'data' / 'real_sources'
QASPER_MUTATED_ZIP = REAL_SOURCES / 'dev' / '2105-03011' / 'mutated.zip'
QASPER_REPAIRED_ZIP = REAL_SOURCES / 'dev' / '2105-03011' / 'repaired.zip'


def _load_zip_document(zip_path: Path) -> dict:
    payload = ingest_document(zip_path.name, zip_path.read_bytes())
    return payload['document']


class PatchWorkbenchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.qasper_mutated = _load_zip_document(QASPER_MUTATED_ZIP)
        cls.qasper_mutated_review = review(copy.deepcopy(cls.qasper_mutated))
        cls.qasper_repaired = _load_zip_document(QASPER_REPAIRED_ZIP)
        cls.qasper_repaired_review = review(copy.deepcopy(cls.qasper_repaired))

    def test_immutability_never_mutates_input_or_baseline(self) -> None:
        doc = copy.deepcopy(self.qasper_mutated)
        doc_snapshot = copy.deepcopy(doc)
        doc_hash_before = digest(doc)

        baseline = copy.deepcopy(self.qasper_mutated_review)
        baseline_snapshot = copy.deepcopy(baseline)

        edits = [{
            'target_type': 'paragraph',
            'paragraph_id': 'PG1-P49',
            'target_quote': '92.4%',
            'replacement_text': '91.4%',
        }]
        edits_snapshot = copy.deepcopy(edits)

        result = run_sandbox_patch_recheck(doc, edits, baseline_review=baseline)

        self.assertTrue(result['ok'])
        self.assertEqual(doc, doc_snapshot)
        self.assertEqual(digest(doc), doc_hash_before)
        self.assertEqual(baseline, baseline_snapshot)
        self.assertEqual(edits, edits_snapshot)

        # Verify original paragraph in caller's document still contains 92.4%
        p49 = next(p for p in doc['manuscript']['paragraphs'] if p['id'] == 'PG1-P49')
        self.assertIn('92.4%', p49['text'])
        self.assertNotIn('91.4%', p49['text'])

    def test_qasper_mutated_paragraph_patch_closes_auditprobe_conflict(self) -> None:
        doc = copy.deepcopy(self.qasper_mutated)
        target_id = 'ledger.table_conflict.accuracy.test.auditprobe'

        # Confirm target finding is open and confirmed in baseline
        baseline_ids = {f['id']: f['status'] for f in self.qasper_mutated_review['findings']}
        self.assertEqual(baseline_ids.get(target_id), 'confirmed')

        result = run_sandbox_patch_recheck(
            doc,
            [{
                'target_type': 'paragraph',
                'paragraph_id': 'PG1-P49',
                'target_quote': '92.4%',
                'replacement_text': '91.4%',
            }],
        )

        self.assertTrue(result['ok'])
        self.assertTrue(result['changed'])
        self.assertTrue(result['sandbox_only'])
        self.assertFalse(result['original_workspace_mutated'])
        self.assertFalse(result['llm_called'])
        self.assertEqual(result['honesty_notice'], HONESTY_NOTICE)
        self.assertNotEqual(result['sha256_before'], result['sha256_after'])
        self.assertEqual(result['sha256_before'], digest(doc))

        closed_ids = [f['id'] for f in result['closed_findings']]
        self.assertIn(target_id, closed_ids)
        self.assertEqual(result['new_findings'], [])

        self.assertEqual(result['counts_before']['confirmed'], 1)
        self.assertEqual(result['counts_after']['confirmed'], 0)
        self.assertEqual(result['delta']['confirmed'], -1)
        self.assertEqual(result['delta']['closed'], 1)
        self.assertEqual(result['delta']['new'], 0)
        # Strict invariant: before_total - closed + new == after_total
        self.assertEqual(
            result['counts_before']['total'] - len(result['closed_findings']) + len(result['new_findings']),
            result['counts_after']['total'],
        )

        # Unified patch verification
        patch_text = result['unified_patch']
        self.assertIn('--- a/lh_audit_probe.tex', patch_text)
        self.assertIn('+++ b/lh_audit_probe.tex', patch_text)
        self.assertIn('@@ ', patch_text)
        self.assertIn('-On CIFAR-10, AuditProbe reaches 92.4%', patch_text)
        self.assertIn('+On CIFAR-10, AuditProbe reaches 91.4%', patch_text)
        self.assertTrue(result['patch_filename'].endswith('.patch'))

    def test_table_cell_patch_closes_conflict_and_preserves_cell_offsets(self) -> None:
        doc = copy.deepcopy(self.qasper_mutated)
        target_id = 'ledger.table_conflict.accuracy.test.auditprobe'

        # Edit PG1-T6 row 1 col 1 ("91.4" -> "92.40", changing string length to verify offset recalculation)
        result = run_sandbox_patch_recheck(
            doc,
            [{
                'target_type': 'table_cell',
                'table_id': 'PG1-T6',
                'row': 1,
                'col': 1,
                'replacement_text': '92.40',
            }],
            baseline_review=self.qasper_mutated_review,
        )

        self.assertTrue(result['ok'])
        self.assertTrue(result['sandbox_only'])
        self.assertFalse(result['original_workspace_mutated'])
        self.assertIn(target_id, [f['id'] for f in result['closed_findings']])
        self.assertEqual(result['counts_after']['confirmed'], 0)
        self.assertEqual(result['new_findings'], [])
        self.assertIn('-AuditProbe (ours) | 91.4', result['unified_patch'])
        self.assertIn('+AuditProbe (ours) | 92.40', result['unified_patch'])

        # Also verify shorthand table_id alias ("T6") works cleanly
        alias_result = run_sandbox_patch_recheck(
            doc,
            [{
                'target_type': 'table_cell',
                'table_id': 'T6',
                'row': 1,
                'col': 1,
                'replacement_text': '92.4',
            }],
            baseline_review=self.qasper_mutated_review,
        )
        self.assertIn(target_id, [f['id'] for f in alias_result['closed_findings']])

    def test_paragraph_edit_on_table_paragraph_and_noop_edit(self) -> None:
        doc = copy.deepcopy(self.qasper_mutated)
        # Replacing inside a single cell of a table paragraph preserves table structure
        res = run_sandbox_patch_recheck(
            doc,
            [{
                'target_type': 'paragraph',
                'paragraph_id': 'PG1-T6',
                'target_quote': '91.4',
                'replacement_text': '92.40',
            }],
            baseline_review=self.qasper_mutated_review,
        )
        self.assertTrue(res['ok'])
        self.assertIn('ledger.table_conflict.accuracy.test.auditprobe', [f['id'] for f in res['closed_findings']])

        # Crossing cell separator boundary is safely rejected
        with self.assertRaises(ValueError):
            run_sandbox_patch_recheck(
                doc,
                [{
                    'target_type': 'paragraph',
                    'paragraph_id': 'PG1-T6',
                    'target_quote': 'AuditProbe (ours) | 91.4',
                    'replacement_text': 'AuditProbe | 92.4',
                }],
            )

        # No-op replacement reports changed=False and empty unified_patch cleanly
        noop = run_sandbox_patch_recheck(
            doc,
            [{
                'target_type': 'paragraph',
                'paragraph_id': 'PG1-P49',
                'target_quote': '92.4%',
                'replacement_text': '92.4%',
            }],
            baseline_review=self.qasper_mutated_review,
        )
        self.assertTrue(noop['ok'])
        self.assertFalse(noop['changed'])
        self.assertEqual(noop['unified_patch'], '')
        self.assertEqual(noop['closed_findings'], [])
        self.assertEqual(noop['new_findings'], [])

    def test_regression_detection_surfaces_new_findings(self) -> None:
        doc = copy.deepcopy(self.qasper_repaired)
        target_id = 'ledger.table_conflict.accuracy.test.auditprobe'

        baseline_ids = {f['id'] for f in self.qasper_repaired_review['findings']}
        self.assertNotIn(target_id, baseline_ids)
        self.assertEqual(self.qasper_repaired_review['summary']['confirmed'], 0)

        # Introduce a brand-new conflict: change 92.4% -> 97.8% in PG1-P49 (repaired.zip has 92.4% vs table 92.4)
        result = run_sandbox_patch_recheck(
            doc,
            [{
                'target_type': 'paragraph',
                'paragraph_id': 'PG1-P49',
                'target_quote': '92.4%',
                'replacement_text': '97.8%',
            }],
            baseline_review=self.qasper_repaired_review,
        )

        self.assertTrue(result['ok'])
        self.assertEqual(result['closed_findings'], [])
        new_ids = [f['id'] for f in result['new_findings']]
        self.assertIn(target_id, new_ids)
        self.assertEqual(result['counts_before']['confirmed'], 0)
        self.assertEqual(result['counts_after']['confirmed'], 1)
        self.assertEqual(result['delta']['new'], 1)
        self.assertEqual(
            result['counts_before']['total'] - len(result['closed_findings']) + len(result['new_findings']),
            result['counts_after']['total'],
        )

    def test_missing_target_quote_and_invalid_targets_rejected_cleanly(self) -> None:
        doc = copy.deepcopy(self.qasper_mutated)

        # 1. Target quote not found verbatim
        with self.assertRaises(ValueError) as ctx:
            run_sandbox_patch_recheck(
                doc,
                [{
                    'target_type': 'paragraph',
                    'paragraph_id': 'PG1-P49',
                    'target_quote': 'NON_EXISTENT_99.9%',
                    'replacement_text': '91.4%',
                }],
            )
        self.assertIn('未找到逐字目标片段', str(ctx.exception))

        # 2. Missing paragraph_id
        with self.assertRaises(ValueError) as ctx_pid:
            run_sandbox_patch_recheck(
                doc,
                [{
                    'target_type': 'paragraph',
                    'paragraph_id': 'P_DOES_NOT_EXIST',
                    'target_quote': '92.4%',
                    'replacement_text': '91.4%',
                }],
            )
        self.assertIn('未找到目标段落', str(ctx_pid.exception))

        # 3. Empty edits list
        with self.assertRaises(ValueError):
            run_sandbox_patch_recheck(doc, [])

        # 4. Empty target_quote
        with self.assertRaises(ValueError):
            run_sandbox_patch_recheck(
                doc,
                [{
                    'target_type': 'paragraph',
                    'paragraph_id': 'PG1-P49',
                    'target_quote': '',
                    'replacement_text': '91.4%',
                }],
            )

        # 5. Table cell out-of-bounds & newline rejected
        with self.assertRaises(ValueError):
            run_sandbox_patch_recheck(
                doc,
                [{
                    'target_type': 'table_cell',
                    'table_id': 'PG1-T6',
                    'row': 99,
                    'col': 1,
                    'replacement_text': '92.4',
                }],
            )

        with self.assertRaises(ValueError):
            run_sandbox_patch_recheck(
                doc,
                [{
                    'target_type': 'table_cell',
                    'table_id': 'PG1-T6',
                    'row': 1,
                    'col': 1,
                    'replacement_text': '92.4\n93.0',
                }],
            )

    def test_suggest_quick_edits_verbatim_and_roundtrip(self) -> None:
        doc = copy.deepcopy(self.qasper_mutated)
        suggestions = suggest_quick_edits(doc, self.qasper_mutated_review)

        self.assertGreaterEqual(len(suggestions), 1)
        self.assertLessEqual(len(suggestions), 3)

        para_map = {p['id']: p['text'] for p in doc['manuscript']['paragraphs']}
        for item in suggestions:
            self.assertIn(item['paragraph_id'], para_map)
            # Zero hallucination: target_quote MUST appear verbatim in the paragraph text
            self.assertIn(item['target_quote'], para_map[item['paragraph_id']])

        # Top suggestion should prioritize the confirmed AuditProbe conflict
        top = suggestions[0]
        self.assertEqual(top['finding_id'], 'ledger.table_conflict.accuracy.test.auditprobe')
        self.assertEqual(top['paragraph_id'], 'PG1-P49')
        self.assertEqual(top['target_quote'], '92.4')
        self.assertEqual(top['suggested_replacement'], '91.4')
        self.assertEqual(top['source_path'], 'lh_audit_probe.tex')

        # Applying the top suggestion in sandbox recheck must close the confirmed finding
        recheck = run_sandbox_patch_recheck(
            doc,
            [{
                'target_type': top['target_type'],
                'paragraph_id': top['paragraph_id'],
                'target_quote': top['target_quote'],
                'replacement_text': top['suggested_replacement'],
            }],
            baseline_review=self.qasper_mutated_review,
        )
        self.assertIn(top['finding_id'], [f['id'] for f in recheck['closed_findings']])
        self.assertEqual(recheck['counts_after']['confirmed'], 0)

    def test_suggest_quick_edits_on_synthetic_sample(self) -> None:
        doc = sample_input()
        base = review(doc)
        suggestions = suggest_quick_edits(doc, base)

        self.assertGreaterEqual(len(suggestions), 1)
        self.assertLessEqual(len(suggestions), 3)
        para_map = {p['id']: p['text'] for p in doc['manuscript']['paragraphs']}
        for item in suggestions:
            self.assertIn(item['paragraph_id'], para_map)
            self.assertIn(item['target_quote'], para_map[item['paragraph_id']])


if __name__ == '__main__':
    unittest.main()
