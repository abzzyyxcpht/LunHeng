"""Unit tests for prototype.version_compare (cross-version deterministic audit comparator)."""
from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from prototype.engine import rebuttal, review, sample_input, sample_revision
from prototype.session_store import SessionStore
from prototype.version_compare import (
    SCHEMA,
    compare_audit_sessions,
    compare_qasper_demo_versions,
    compare_sessions_request,
)


class VersionCompareSyntheticTests(unittest.TestCase):
    def _build_two_synthetic_sessions(self):
        left = {
            'id': 'a' * 32,
            'title': 'Synthetic Paper v1',
            'version': 1,
            'saved_at': '2026-04-01T10:00:00+00:00',
            'review': {
                'version': 1,
                'input_hash': '1' * 64,
                'integrity': {
                    'result_hash': '2' * 64,
                    'chain_head': '3' * 64,
                },
                'input_snapshot': {
                    'manuscript': {
                        'title': 'Synthetic Paper v1',
                        'paragraphs': [
                            {'id': 'P1', 'text': 'Reported accuracy is 92.4%.'},
                            {'id': 'P2', 'text': 'Table 1 reports 91.4%.'},
                            {'id': 'P3', 'text': 'Methods description.'},
                        ],
                    },
                    'experiment': {},
                },
                'findings': [
                    {
                        'id': 'f.resolved.marked',
                        'role': 'ledger',
                        'status': 'confirmed',
                        'severity': 'high',
                        'title': '摘要与表格数值不一致',
                        'detail': '92.4% vs 91.4%',
                        'anchors': [{'kind': 'span', 'ref': 'P1', 'paragraph_id': 'P1', 'label': '§P1'}],
                    },
                    {
                        'id': 'f.resolved.absent',
                        'role': 'references',
                        'status': 'needs_verification',
                        'severity': 'medium',
                        'title': '引文年份待核实',
                        'anchors': [{'kind': 'paragraph', 'ref': 'P2', 'label': '§P2'}],
                    },
                    {
                        'id': 'f.persistent.steady',
                        'role': 'data',
                        'status': 'unverified',
                        'severity': 'high',
                        'title': '缺少逐行训练测试划分清单',
                        'anchors': [{'kind': 'data', 'ref': 'experiment.train_ids', 'label': '训练集清单'}],
                    },
                    {
                        'id': 'f.persistent.escalated',
                        'role': 'statistics',
                        'status': 'needs_verification',
                        'severity': 'medium',
                        'title': '统计口径待复核',
                        'anchors': [{'kind': 'paragraph', 'ref': 'P3', 'label': '§P3'}],
                    },
                    {
                        'id': 'f.reopened.later',
                        'role': 'scope',
                        'status': 'resolved',
                        'severity': 'low',
                        'title': '外推范围曾已修订',
                        'anchors': [{'kind': 'paragraph', 'ref': 'P1', 'label': '§P1'}],
                    },
                ],
            },
            'provenance': {
                'filename': 'synthetic-v1.zip',
                'sha256': 'a' * 64,
                'source_files': {
                    'main.tex': '10' * 32,
                    'sections/results.tex': '20' * 32,
                    'sections/legacy.tex': '30' * 32,
                },
            },
        }

        right = {
            'id': 'b' * 32,
            'title': 'Synthetic Paper v2',
            'version': 2,
            'saved_at': '2026-04-02T10:00:00+00:00',
            'review': {
                'version': 2,
                'input_hash': '4' * 64,
                'integrity': {
                    'result_hash': '5' * 64,
                    'chain_head': '6' * 64,
                },
                'input_snapshot': {
                    'manuscript': {
                        'title': 'Synthetic Paper v2',
                        'paragraphs': [
                            {'id': 'P1', 'text': 'Reported accuracy is 91.4%.'},
                            {'id': 'P2', 'text': 'Table 1 reports 91.4%.'},
                            {'id': 'P3', 'text': 'Methods updated.'},
                            {'id': 'P4', 'text': 'Added limitation section.'},
                        ],
                    },
                    'experiment': {},
                },
                'findings': [
                    {
                        'id': 'f.resolved.marked',
                        'role': 'ledger',
                        'status': 'resolved',
                        'severity': 'high',
                        'title': '摘要与表格数值不一致',
                        'anchors': [{'kind': 'span', 'ref': 'P1', 'paragraph_id': 'P1', 'label': '§P1'}],
                    },
                    {
                        'id': 'f.persistent.steady',
                        'role': 'data',
                        'status': 'unverified',
                        'severity': 'high',
                        'title': '缺少逐行训练测试划分清单',
                        'anchors': [{'kind': 'data', 'ref': 'experiment.train_ids', 'label': '训练集清单'}],
                    },
                    {
                        'id': 'f.persistent.escalated',
                        'role': 'statistics',
                        'status': 'confirmed',
                        'severity': 'high',
                        'title': '统计口径确认冲突',
                        'anchors': [{'kind': 'paragraph', 'ref': 'P3', 'label': '§P3'}],
                    },
                    {
                        'id': 'f.reopened.later',
                        'role': 'scope',
                        'status': 'needs_verification',
                        'severity': 'medium',
                        'title': '外推范围再次触发待核实',
                        'anchors': [{'kind': 'paragraph', 'ref': 'P4', 'label': '§P4'}],
                    },
                    {
                        'id': 'f.regression.new',
                        'role': 'ledger',
                        'status': 'confirmed',
                        'severity': 'high',
                        'title': '新增表格 F1 数值回归冲突',
                        'anchors': [{'kind': 'span', 'ref': 'P999', 'paragraph_id': 'P999', 'label': '断链测试'}],
                    },
                ],
            },
            'provenance': {
                'filename': 'synthetic-v2.zip',
                'sha256': 'b' * 64,
                'source_files': {
                    'main.tex': '10' * 32,
                    'sections/results.tex': '21' * 32,
                    'sections/limitations.tex': '40' * 32,
                },
            },
        }
        return left, right

    def test_synthetic_two_version_comparison_deltas_and_source_diff(self):
        left, right = self._build_two_synthetic_sessions()
        result = compare_audit_sessions(left, right)

        self.assertEqual(result['schema'], SCHEMA)
        self.assertFalse(result['llm_called'])
        self.assertFalse(result['network_called'])

        resolved_ids = {f['id'] for f in result['resolved_findings']}
        new_ids = {f['id'] for f in result['new_findings']}
        persistent_ids = {f['id'] for f in result['persistent_findings']}

        self.assertEqual(resolved_ids, {'f.resolved.marked', 'f.resolved.absent'})
        self.assertEqual(new_ids, {'f.regression.new', 'f.reopened.later'})
        self.assertEqual(persistent_ids, {'f.persistent.steady', 'f.persistent.escalated'})

        by_resolved = {f['id']: f for f in result['resolved_findings']}
        self.assertEqual(by_resolved['f.resolved.marked']['resolution_kind'], 'marked_resolved')
        self.assertEqual(by_resolved['f.resolved.absent']['resolution_kind'], 'absent_in_after')
        self.assertEqual(by_resolved['f.resolved.absent']['status_after'], 'absent')

        by_new = {f['id']: f for f in result['new_findings']}
        self.assertEqual(by_new['f.regression.new']['regression_kind'], 'newly_introduced')
        self.assertEqual(by_new['f.reopened.later']['regression_kind'], 'reopened')

        by_pers = {f['id']: f for f in result['persistent_findings']}
        self.assertTrue(by_pers['f.persistent.escalated']['status_changed'])
        self.assertTrue(by_pers['f.persistent.escalated']['severity_changed'])
        self.assertFalse(by_pers['f.persistent.steady']['status_changed'])

        m = result['metrics']
        self.assertEqual(m['confirmed_before'], 1)
        self.assertEqual(m['confirmed_after'], 2)
        self.assertEqual(m['confirmed_delta'], 1)

        self.assertEqual(m['needs_verification_before'], 3)
        self.assertEqual(m['needs_verification_after'], 2)
        self.assertEqual(m['needs_verification_delta'], -1)

        self.assertEqual(m['paragraph_count_before'], 3)
        self.assertEqual(m['paragraph_count_after'], 4)
        self.assertEqual(m['paragraph_count_delta'], 1)

        # Left: 5 findings, 4 have valid paragraph anchors (P1, P2, P3, P1); f.persistent.steady has data anchor only -> 4/5 = 0.8
        self.assertEqual(m['anchor_coverage_before']['numerator'], 4)
        self.assertEqual(m['anchor_coverage_before']['denominator'], 5)
        self.assertAlmostEqual(m['anchor_coverage_before']['ratio'], 0.8, places=4)

        # Right: 5 findings, 3 have valid paragraph anchors (P1, P3, P4); P999 does NOT exist in manuscript, data anchor not paragraph -> 3/5 = 0.6
        self.assertEqual(m['anchor_coverage_after']['numerator'], 3)
        self.assertEqual(m['anchor_coverage_after']['denominator'], 5)
        self.assertAlmostEqual(m['anchor_coverage_after']['ratio'], 0.6, places=4)
        self.assertAlmostEqual(m['anchor_coverage_delta']['ratio_delta'], -0.2, places=4)
        self.assertAlmostEqual(m['anchor_coverage_delta']['percent_points'], -20.0, places=1)

        # Source file SHA-256 diff
        sfc = result['source_file_changes']
        self.assertTrue(sfc['available'])
        self.assertEqual(sfc['total_before'], 3)
        self.assertEqual(sfc['total_after'], 3)
        self.assertEqual(sfc['changed_count'], 3)
        self.assertEqual(sfc['unchanged_count'], 1)
        self.assertEqual([x['path'] for x in sfc['modified']], ['sections/results.tex'])
        self.assertEqual(sfc['modified'][0]['before_sha256'], '20' * 32)
        self.assertEqual(sfc['modified'][0]['after_sha256'], '21' * 32)
        self.assertEqual([x['path'] for x in sfc['added']], ['sections/limitations.tex'])
        self.assertEqual([x['path'] for x in sfc['removed']], ['sections/legacy.tex'])
        self.assertEqual([x['path'] for x in sfc['unchanged']], ['main.tex'])

        # Markdown export checks
        md = result['markdown_report']
        self.assertIn('1' * 64, md)
        self.assertIn('4' * 64, md)
        self.assertIn('20' * 32, md)
        self.assertIn('21' * 32, md)
        self.assertIn('sections/results.tex', md)
        self.assertIn('f.regression.new', md)
        self.assertIn('0 次模型调用', md)
        self.assertIn('不构成第三方可信时间戳', md)

    def test_zero_denominator_anchor_coverage_never_fakes_percentage(self):
        empty_left = {
            'title': 'Empty Findings v1',
            'review': {
                'version': 1,
                'input_hash': 'c' * 64,
                'input_snapshot': {'manuscript': {'title': 'Empty v1', 'paragraphs': [{'id': 'P1', 'text': 'Hello'}]}},
                'findings': [],
            },
        }
        non_empty_right = {
            'title': 'With One Finding v2',
            'review': {
                'version': 2,
                'input_hash': 'd' * 64,
                'input_snapshot': {'manuscript': {'title': 'With One v2', 'paragraphs': [{'id': 'P1', 'text': 'Hello'}]}},
                'findings': [
                    {
                        'id': 'f.one',
                        'role': 'ledger',
                        'status': 'confirmed',
                        'severity': 'high',
                        'title': '单条冲突',
                        'anchors': [{'kind': 'paragraph', 'ref': 'P1', 'label': '§P1'}],
                    }
                ],
            },
        }

        result = compare_audit_sessions(empty_left, non_empty_right)
        m = result['metrics']
        self.assertEqual(m['anchor_coverage_before']['numerator'], 0)
        self.assertEqual(m['anchor_coverage_before']['denominator'], 0)
        self.assertIsNone(m['anchor_coverage_before']['ratio'])
        self.assertIsNone(m['anchor_coverage_before']['percent'])
        self.assertNotIn('0%', m['anchor_coverage_before']['display'])
        self.assertIsNotNone(m['anchor_coverage_before']['reason'])

        self.assertEqual(m['anchor_coverage_after']['numerator'], 1)
        self.assertEqual(m['anchor_coverage_after']['denominator'], 1)
        self.assertAlmostEqual(m['anchor_coverage_after']['ratio'], 1.0, places=4)

        self.assertIsNone(m['anchor_coverage_delta']['ratio_delta'])
        self.assertIsNone(m['anchor_coverage_delta']['percent_points'])
        self.assertIsNotNone(m['anchor_coverage_delta']['reason'])
        self.assertIn('0/0', result['markdown_report'])

    def test_right_zero_denominator_and_no_source_files_and_direct_reviews(self):
        rev1 = review(sample_input())
        rev2 = rebuttal(rev1, sample_revision(), '已修订样本泄漏与准确率')
        direct = compare_audit_sessions(rev1, rev2)
        self.assertEqual(direct['schema'], SCHEMA)
        self.assertFalse(direct['source_file_changes']['available'])
        self.assertEqual(direct['source_file_changes']['changed_count'], 0)
        self.assertGreater(direct['metrics']['resolved_count'], 0)
        self.assertEqual(direct['new_findings'], [])

        # Right side zero findings must also never fake 0%
        right_empty = {
            'title': 'Clean v2',
            'review': {
                'version': 2,
                'input_hash': 'e' * 64,
                'input_snapshot': {'manuscript': {'title': 'Clean v2', 'paragraphs': [{'id': 'P1', 'text': 'Ok'}]}},
                'findings': [],
            },
        }
        res_empty_right = compare_audit_sessions(rev1, right_empty)
        self.assertIsNone(res_empty_right['metrics']['anchor_coverage_after']['ratio'])
        self.assertIsNone(res_empty_right['metrics']['anchor_coverage_delta']['ratio_delta'])

        with self.assertRaises(ValueError):
            compare_audit_sessions('not-a-dict', right_empty)


class VersionCompareRealQasperTests(unittest.TestCase):
    def test_real_qasper_demo_versions_is_deterministic_across_runs(self):
        first = compare_qasper_demo_versions()
        second = compare_qasper_demo_versions()
        self.assertEqual(first['left']['input_hash'], second['left']['input_hash'])
        self.assertEqual(first['right']['input_hash'], second['right']['input_hash'])
        self.assertEqual(first['left']['result_hash'], second['left']['result_hash'])
        self.assertEqual(first['right']['result_hash'], second['right']['result_hash'])
        self.assertEqual(
            [f['id'] for f in first['resolved_findings']],
            [f['id'] for f in second['resolved_findings']],
        )
        self.assertEqual(first['source_file_changes'], second['source_file_changes'])
    def test_real_qasper_demo_versions_closure_and_hashes(self):
        result = compare_qasper_demo_versions()

        self.assertEqual(result['schema'], SCHEMA)
        self.assertEqual(result['mode'], 'qasper_demo')
        self.assertFalse(result['llm_called'])
        self.assertFalse(result['network_called'])

        resolved_ids = [f['id'] for f in result['resolved_findings']]
        self.assertIn('ledger.table_conflict.accuracy.test.auditprobe', resolved_ids)
        self.assertEqual(result['new_findings'], [])

        m = result['metrics']
        self.assertEqual(m['confirmed_before'], 1)
        self.assertEqual(m['confirmed_after'], 0)
        self.assertEqual(m['confirmed_delta'], -1)
        self.assertEqual(m['needs_verification_before'], 4)
        self.assertEqual(m['needs_verification_after'], 4)
        self.assertEqual(m['needs_verification_delta'], 0)
        self.assertEqual(m['resolved_count'], 1)
        self.assertEqual(m['new_count'], 0)
        self.assertEqual(m['persistent_count'], 4)

        # Anchor coverage matches insights.py exact numerator/denominator (2/5 -> 1/4)
        self.assertEqual(m['anchor_coverage_before']['numerator'], 2)
        self.assertEqual(m['anchor_coverage_before']['denominator'], 5)
        self.assertAlmostEqual(m['anchor_coverage_before']['ratio'], 0.4, places=4)
        self.assertEqual(m['anchor_coverage_after']['numerator'], 1)
        self.assertEqual(m['anchor_coverage_after']['denominator'], 4)
        self.assertAlmostEqual(m['anchor_coverage_after']['ratio'], 0.25, places=4)

        self.assertEqual(m['paragraph_count_before'], 92)
        self.assertEqual(m['paragraph_count_after'], 92)

        # Exact multi-file LaTeX SHA-256 diff catches lh_audit_probe.tex only
        sfc = result['source_file_changes']
        self.assertTrue(sfc['available'])
        self.assertEqual(sfc['changed_count'], 1)
        self.assertEqual(sfc['unchanged_count'], 9)
        self.assertEqual(len(sfc['modified']), 1)
        self.assertEqual(sfc['modified'][0]['path'], 'lh_audit_probe.tex')
        before_sha = sfc['modified'][0]['before_sha256']
        after_sha = sfc['modified'][0]['after_sha256']
        self.assertEqual(len(before_sha), 64)
        self.assertEqual(len(after_sha), 64)
        self.assertNotEqual(before_sha, after_sha)

        # Markdown export contains exact hashes and honest scope notice
        md = result['markdown_report']
        self.assertIn(result['left']['input_hash'], md)
        self.assertIn(result['right']['input_hash'], md)
        self.assertIn(result['left']['chain_head'], md)
        self.assertIn(result['right']['chain_head'], md)
        self.assertIn(result['left']['provenance_sha256'], md)
        self.assertIn(result['right']['provenance_sha256'], md)
        self.assertIn(before_sha, md)
        self.assertIn(after_sha, md)
        self.assertIn('ledger.table_conflict.accuracy.test.auditprobe', md)
        self.assertIn('诚实边界声明', md)
        self.assertIn('不预测期刊录用结果', md)


class VersionCompareSessionStoreRequestTests(unittest.TestCase):
    def test_compare_sessions_request_with_saved_store_and_demo_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = SessionStore(Path(tmp) / 'sessions.sqlite3')

            # Works even on empty database via qasper_demo mode
            demo = compare_sessions_request(store, {'mode': 'qasper_demo'})
            self.assertEqual(demo['mode'], 'qasper_demo')
            self.assertEqual(demo['metrics']['confirmed_delta'], -1)
            self.assertEqual(demo['new_findings'], [])

            # Save two real deterministic sessions and compare them by ID
            rev1 = review(sample_input())
            rev2 = rebuttal(rev1, sample_revision(), '已修正数据泄漏与准确率并核对引文')
            sid1 = store.save({'review': rev1, 'history': [rev1]})
            sid2 = store.save({'review': rev2, 'history': [rev1, rev2]})

            cmp_result = compare_sessions_request(
                store, {'left_session_id': sid1, 'right_session_id': sid2}
            )
            self.assertEqual(cmp_result['mode'], 'sessions')
            self.assertEqual(cmp_result['left']['session_id'], sid1)
            self.assertEqual(cmp_result['right']['session_id'], sid2)
            self.assertGreater(cmp_result['metrics']['resolved_count'], 0)
            self.assertLess(cmp_result['metrics']['confirmed_delta'], 0)
            self.assertEqual(cmp_result['new_findings'], [])

            # Guardrail checks
            with self.assertRaises(ValueError):
                compare_sessions_request(store, {'left_session_id': sid1, 'right_session_id': sid1})
            with self.assertRaises(ValueError):
                compare_sessions_request(store, {'left_session_id': 'bad-id', 'right_session_id': sid2})
            with self.assertRaises(ValueError):
                compare_sessions_request(store, {'left_session_id': '0' * 32, 'right_session_id': sid2})


if __name__ == '__main__':
    unittest.main()
