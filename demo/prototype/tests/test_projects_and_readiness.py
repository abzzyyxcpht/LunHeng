"""Unit tests for prototype.projects_store and prototype.submission_readiness.

Covers:
  - SQLite WAL multi-project workspace store CRUD, pinning, archiving, session
    linking/unlinking, custom checklist persistence across reopen, and honest
    single default workspace seeding (zero mock papers).
  - Deterministic 12-dimension pre-submission readiness analysis on real bundled
    QASPER mutated.zip vs repaired.zip (proving table_prose_consistency flips
    from attention -> pass) and CASIMIR original.zip.
  - Zero-fake-score honesty invariant, edge cases, and Markdown checklist export.

Zero LLM calls and zero external network calls.
"""
from __future__ import annotations

from pathlib import Path
import sqlite3
import tempfile
import unittest

from prototype.engine import rebuttal, review, sample_input, sample_revision
from prototype.ingest import ingest_document
from prototype.tables import render_table
from prototype.projects_store import (
    DEFAULT_PROJECT_NAME,
    SCHEMA as PROJECTS_SCHEMA,
    ProjectWorkspaceStore,
)
from prototype.submission_readiness import (
    HONESTY_NOTICE,
    SCHEMA as READINESS_SCHEMA,
    VALID_STATUSES,
    evaluate_submission_readiness,
)

DEMO_ROOT = Path(__file__).resolve().parents[2]
REAL_SOURCES = DEMO_ROOT / 'prototype' / 'data' / 'real_sources'
QASPER_MUTATED = REAL_SOURCES / 'dev' / '2105-03011' / 'mutated.zip'
QASPER_REPAIRED = REAL_SOURCES / 'dev' / '2105-03011' / 'repaired.zip'
CASIMIR_ORIGINAL = REAL_SOURCES / 'holdout' / '2403-00241' / 'original.zip'

EXPECTED_12_IDS = [
    'objective_conclusion_presence',
    'sample_size_consistency',
    'table_prose_consistency',
    'statistical_recomputation',
    'figure_table_references',
    'reference_metadata_completeness',
    'reproducibility_details',
    'data_code_availability',
    'ethics_irb_statement',
    'conflict_of_interest',
    'author_contributions',
    'open_findings_closure',
]


def _ingest_zip(path: Path) -> dict:
    return ingest_document(path.name, path.read_bytes())['document']


class ProjectWorkspaceStoreTests(unittest.TestCase):
    def test_wal_mode_and_honest_single_default_seed_on_first_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / 'projects.sqlite3'
            store = ProjectWorkspaceStore(db_path)

            conn = sqlite3.connect(db_path)
            try:
                mode = conn.execute('PRAGMA journal_mode').fetchone()[0]
            finally:
                conn.close()
            self.assertEqual(str(mode).lower(), 'wal')

            # First read seeds ONE clean default workspace with ZERO mock papers.
            projects = store.list_projects()
            self.assertEqual(len(projects), 1)
            default_proj = projects[0]
            self.assertEqual(default_proj['name'], DEFAULT_PROJECT_NAME)
            self.assertEqual(default_proj['status'], 'active')
            self.assertFalse(default_proj['pinned'])
            self.assertEqual(default_proj['linked_sessions'], [])
            self.assertEqual(default_proj['session_count'], 0)
            self.assertEqual(default_proj['checklist'], [])

            # Subsequent reads do not duplicate default workspace.
            self.assertEqual(len(store.list_projects(include_archived=True)), 1)

            # Deleting the default workspace does NOT silently resurrect it.
            self.assertTrue(store.delete_project(default_proj['id']))
            self.assertEqual(store.list_projects(include_archived=True), [])

    def test_create_before_first_read_does_not_add_extra_default_project(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = ProjectWorkspaceStore(Path(tmp) / 'projects.sqlite3')
            created = store.create_project('ACL 2026 主稿', venue_target='ACL 2026', tags=['NLP', 'QA'])
            listed = store.list_projects()
            self.assertEqual(len(listed), 1)
            self.assertEqual(listed[0]['id'], created['id'])
            self.assertEqual(listed[0]['tags'], ['NLP', 'QA'])

    def test_full_crud_pin_archive_link_checklist_and_persistence_across_reopen(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / 'projects.sqlite3'
            store = ProjectWorkspaceStore(db_path)

            # Trigger initial default seed
            initial = store.list_projects()
            default_id = initial[0]['id']

            # Create two real projects
            p_nature = store.create_project(
                '临床影像预审项目',
                venue_target='Nature Medicine',
                tags=['医疗AI', '多中心', '医疗AI'],  # duplicate tag deduplicated
                notes='第一轮审稿前核查',
            )
            p_acl = store.create_project(
                'QASPER 实稿复核',
                venue_target='NAACL / ACL',
                tags='NLP, LaTeX, 实证',
            )
            self.assertEqual(p_nature['tags'], ['医疗AI', '多中心'])
            self.assertEqual(p_acl['tags'], ['NLP', 'LaTeX', '实证'])

            # Pin p_nature -> must sort first among active projects
            updated_nature = store.update_project(
                p_nature['id'],
                pinned=True,
                venue_target='Nature Biomedical Engineering',
                notes='已更新目标期刊',
            )
            self.assertTrue(updated_nature['pinned'])
            self.assertEqual(updated_nature['venue_target'], 'Nature Biomedical Engineering')
            active_ids = [p['id'] for p in store.list_projects(include_archived=False)]
            self.assertEqual(active_ids[0], p_nature['id'])

            # Archive default project -> excluded when include_archived=False, visible when True
            store.update_project(default_id, status='archived')
            active_after_archive = store.list_projects(include_archived=False)
            self.assertNotIn(default_id, [p['id'] for p in active_after_archive])
            all_after_archive = store.list_projects(include_archived=True)
            self.assertIn(default_id, [p['id'] for p in all_after_archive])

            # Link & upsert sessions
            sid_a = 'a' * 32
            sid_b = 'b' * 32
            link1 = store.link_session(p_acl['id'], sid_a, manuscript_title='QASPER 初稿', role_label='baseline')
            self.assertEqual(link1['role_label'], 'baseline')
            link1_upd = store.link_session(p_acl['id'], sid_a, manuscript_title='QASPER 修订稿 v2', role_label='primary')
            self.assertEqual(link1_upd['manuscript_title'], 'QASPER 修订稿 v2')
            self.assertEqual(link1_upd['role_label'], 'primary')
            store.link_session(p_acl['id'], sid_b, manuscript_title='QASPER 补充材料', role_label='appendix')

            # Custom checklist CRUD
            chk1 = store.add_checklist_item(
                p_acl['id'],
                '补充伦理与利益冲突声明',
                category='compliance',
                due_date='2026-06-15',
            )
            chk2 = store.add_checklist_item(
                p_acl['id'],
                '上传匿名复现代码仓库链接',
                category='reproducibility',
                due_date='2026-06-10',
            )
            self.assertFalse(chk1['completed'])
            toggled = store.toggle_checklist_item(chk1['id'])
            self.assertTrue(toggled['completed'])
            toggled_back = store.toggle_checklist_item(chk1['id'], completed=False)
            self.assertFalse(toggled_back['completed'])
            toggled_true = store.toggle_checklist_item(chk2['id'], completed=True)
            self.assertTrue(toggled_true['completed'])

            # Reopen fresh store instance on same SQLite file to verify full persistence
            reopened = ProjectWorkspaceStore(db_path)
            snap = reopened.snapshot(active_project_id=p_acl['id'])
            self.assertEqual(snap['schema'], PROJECTS_SCHEMA)
            self.assertEqual(snap['active_project_id'], p_acl['id'])
            self.assertEqual(snap['counts']['total'], 3)
            self.assertEqual(snap['counts']['active'], 2)
            self.assertEqual(snap['counts']['archived'], 1)
            self.assertEqual(snap['counts']['pinned'], 1)
            self.assertEqual(snap['counts']['linked_sessions_total'], 2)
            self.assertEqual(snap['counts']['checklist_total'], 2)
            self.assertEqual(snap['counts']['checklist_completed'], 1)

            acl_loaded = snap['active_project']
            self.assertIsNotNone(acl_loaded)
            self.assertEqual(acl_loaded['session_count'], 2)
            self.assertEqual({s['session_id'] for s in acl_loaded['linked_sessions']}, {sid_a, sid_b})
            checklist_loaded = reopened.list_checklist(p_acl['id'])
            self.assertEqual(len(checklist_loaded), 2)
            by_chk = {c['id']: c for c in checklist_loaded}
            self.assertFalse(by_chk[chk1['id']]['completed'])
            self.assertTrue(by_chk[chk2['id']]['completed'])

            # Unlink session & delete checklist item
            self.assertTrue(reopened.unlink_session(p_acl['id'], sid_b))
            self.assertFalse(reopened.unlink_session(p_acl['id'], sid_b))
            self.assertTrue(reopened.delete_checklist_item(chk1['id']))
            self.assertFalse(reopened.delete_checklist_item(chk1['id']))
            self.assertEqual(len(reopened.list_checklist(p_acl['id'])), 1)

            # Delete project cascades linked sessions and checklist rows cleanly
            self.assertTrue(reopened.delete_project(p_acl['id']))
            self.assertEqual(reopened.list_checklist(p_acl['id']), [])
            self.assertIsNone(reopened.get_project(p_acl['id']))

    def test_validation_guards(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = ProjectWorkspaceStore(Path(tmp) / 'projects.sqlite3')
            proj = store.create_project('校验测试项目')
            with self.assertRaises(ValueError):
                store.create_project('   ')
            with self.assertRaises(ValueError):
                store.update_project(proj['id'], status='deleted')
            with self.assertRaises(ValueError):
                store.update_project(proj['id'], unknown_field='x')
            with self.assertRaises(ValueError):
                store.update_project('prj_nonexistent', name='x')
            with self.assertRaises(ValueError):
                store.link_session('prj_nonexistent', 'a' * 32)
            with self.assertRaises(ValueError):
                store.add_checklist_item('prj_nonexistent', '任务')
            with self.assertRaises(ValueError):
                store.toggle_checklist_item('chk_nonexistent')


class SubmissionReadinessRealFixturesTests(unittest.TestCase):
    def test_qasper_mutated_vs_repaired_flips_table_prose_consistency_to_pass(self):
        doc_mut = _ingest_zip(QASPER_MUTATED)
        rev_mut = review(doc_mut)
        res_mut = evaluate_submission_readiness(doc_mut, rev_mut)

        doc_rep = _ingest_zip(QASPER_REPAIRED)
        rev_rep = review(doc_rep)
        res_rep = evaluate_submission_readiness(doc_rep, rev_rep)

        for res in (res_mut, res_rep):
            self.assertEqual(res['schema'], READINESS_SCHEMA)
            self.assertFalse(res['llm_called'])
            self.assertFalse(res['network_called'])
            self.assertEqual([d['id'] for d in res['dimensions']], EXPECTED_12_IDS)
            for d in res['dimensions']:
                self.assertIn(d['status'], VALID_STATUSES)

        mut_by_id = {d['id']: d for d in res_mut['dimensions']}
        rep_by_id = {d['id']: d for d in res_rep['dimensions']}

        # Core proof: table_prose_consistency flips attention -> pass after fixing AuditProbe
        self.assertEqual(mut_by_id['table_prose_consistency']['status'], 'attention')
        mut_tp_refs = {a['ref'] for a in mut_by_id['table_prose_consistency']['evidence_anchors']}
        self.assertTrue({'PG1-T6', 'PG1-P49'}.issubset(mut_tp_refs))

        self.assertEqual(rep_by_id['table_prose_consistency']['status'], 'pass')
        self.assertEqual(res_mut['finding_counts']['confirmed'], 1)
        self.assertEqual(res_rep['finding_counts']['confirmed'], 0)

        # Deterministic structure & declarations detected on real QASPER manuscript
        self.assertEqual(rep_by_id['objective_conclusion_presence']['status'], 'pass')
        self.assertEqual(rep_by_id['reproducibility_details']['status'], 'pass')
        self.assertEqual(rep_by_id['data_code_availability']['status'], 'pass')
        self.assertEqual(rep_by_id['ethics_irb_statement']['status'], 'pass')
        self.assertEqual(res_rep['summary']['pass_count'], res_mut['summary']['pass_count'] + 1)

        # Determinism check: calling without explicit review produces identical result
        res_rep_auto = evaluate_submission_readiness(doc_rep)
        self.assertEqual(res_rep_auto['summary'], res_rep['summary'])
        self.assertEqual(
            [(d['id'], d['status']) for d in res_rep_auto['dimensions']],
            [(d['id'], d['status']) for d in res_rep['dimensions']],
        )

    def test_casimir_original_real_manuscript_audit(self):
        doc = _ingest_zip(CASIMIR_ORIGINAL)
        rev = review(doc)
        res = evaluate_submission_readiness(doc, rev)

        self.assertEqual(res['schema'], READINESS_SCHEMA)
        self.assertEqual([d['id'] for d in res['dimensions']], EXPECTED_12_IDS)
        by_id = {d['id']: d for d in res['dimensions']}

        # CASIMIR PG1-P63 triggers Track A sample count conflict (3,733 vs 1,062)
        self.assertEqual(by_id['sample_size_consistency']['status'], 'attention')
        self.assertIn('PG1-P63', {a['ref'] for a in by_id['sample_size_consistency']['evidence_anchors']})

        # CASIMIR tables/figures are all properly cited and have zero table-prose conflicts
        self.assertEqual(by_id['table_prose_consistency']['status'], 'pass')
        self.assertEqual(by_id['figure_table_references']['status'], 'pass')
        self.assertEqual(by_id['objective_conclusion_presence']['status'], 'pass')
        self.assertEqual(by_id['data_code_availability']['status'], 'pass')
        self.assertEqual(by_id['ethics_irb_statement']['status'], 'pass')
        self.assertEqual(by_id['reproducibility_details']['status'], 'pass')

        # Funding present in PG1-P80 without explicit COI -> attention; Ack in PG1-H29 without CRediT -> attention
        self.assertEqual(by_id['conflict_of_interest']['status'], 'attention')
        self.assertIn('PG1-P80', {a['ref'] for a in by_id['conflict_of_interest']['evidence_anchors']})
        self.assertEqual(by_id['author_contributions']['status'], 'attention')
        self.assertEqual(
            [a['ref'] for a in by_id['author_contributions']['evidence_anchors']],
            ['PG1-H29'],
        )


class SubmissionReadinessHonestyAndSyntheticTests(unittest.TestCase):
    def test_zero_fake_score_honesty_invariant_and_markdown_export(self):
        doc = sample_input()
        rev = review(doc)
        res = evaluate_submission_readiness(doc, rev)

        forbidden_tokens = ('score', 'grade', 'rating', 'acceptance', 'probability')
        for key in list(res.keys()) + list(res['summary'].keys()):
            lower = str(key).lower()
            for tok in forbidden_tokens:
                self.assertNotIn(tok, lower, f'Forbidden fake-score field detected: {key}')

        s = res['summary']
        self.assertEqual(s['checked_total'], 12)
        self.assertEqual(
            s['pass_count'] + s['attention_count'] + s['missing_declaration_count'] + s['not_applicable_count'],
            12,
        )
        self.assertEqual(s['applicable_total'], 12 - s['not_applicable_count'])
        self.assertEqual(res['honesty_notice'], HONESTY_NOTICE)

        md = res['markdown_checklist']
        self.assertIn(HONESTY_NOTICE, md)
        self.assertIn('无综合打分', md)
        for dim_id in EXPECTED_12_IDS:
            self.assertIn(dim_id, md)

    def test_sample_revision_closes_data_and_statistics_dimensions(self):
        doc1 = sample_input()
        rev1 = review(doc1)
        doc2 = sample_revision()
        rev2 = rebuttal(rev1, doc2, '已修正训练测试集泄漏与报告准确率')

        res1 = evaluate_submission_readiness(doc1, rev1)
        res2 = evaluate_submission_readiness(doc2, rev2)
        b1 = {d['id']: d for d in res1['dimensions']}
        b2 = {d['id']: d for d in res2['dimensions']}

        self.assertEqual(b1['sample_size_consistency']['status'], 'attention')
        self.assertEqual(b2['sample_size_consistency']['status'], 'pass')
        self.assertEqual(b1['statistical_recomputation']['status'], 'attention')
        self.assertEqual(b2['statistical_recomputation']['status'], 'pass')

    def test_complete_synthetic_manuscript_achieves_12_of_12_pass_and_edge_cases(self):
        tbl_text, tbl_cells = render_table(
            '表 1\u3000Summary accuracy on DemoBench test set',
            [[('Method', 1), ('Test Accuracy', 1)], [('DemoNet (ours)', 1), ('75.0%', 1)]],
        )
        full_doc = {
            'manuscript': {
                'title': 'Complete Synthetic Study for Readiness Verification',
                'claim_scope': 'local',
                'paragraphs': [
                    {'id': 'P1', 'kind': 'heading', 'text': 'Abstract'},
                    {'id': 'P2', 'text': 'We present a controlled benchmark evaluation on the DemoBench dataset. Table 1 and Figure 1 summarize accuracy on the held-out test split.'},
                    {
                        'id': 'P3',
                        'kind': 'table',
                        'table': {'number': '1', 'header_rows': 1, 'label_columns': 1, 'cells': tbl_cells},
                        'text': tbl_text,
                    },
                    {'id': 'P4', 'kind': 'caption', 'text': '图 1\u3000Training curve across random seeds.'},
                    {'id': 'P5', 'text': 'Training details: We use Adam optimizer with learning rate 1e-4, batch size 32, and 3 random seeds on 1 NVIDIA A100 GPU using PyTorch.'},
                    {'id': 'P6', 'kind': 'heading', 'text': 'Conclusion'},
                    {'id': 'P7', 'text': 'In conclusion, within this single-site benchmark our baseline reaches 75.0% accuracy.'},
                    {'id': 'P8', 'text': 'Data and Code Availability: All code and data are publicly available at https://github.com/example/demobench.'},
                    {'id': 'P9', 'text': 'Ethics Statement: This study was approved by the Institutional Review Board (IRB-2026-01) with informed consent.'},
                    {'id': 'P10', 'text': 'Competing Interests: The authors declare no competing interests. This work was funded by Grant No. NSFC-123456.'},
                    {'id': 'P11', 'text': 'Author Contributions: A.B. led Conceptualization and Methodology; C.D. led Software and Writing.'},
                ],
            },
            'experiment': {
                'train_ids': ['tr1', 'tr2', 'tr3', 'tr4'],
                'test_rows': [
                    {'id': 'te1', 'y_true': 1, 'y_pred': 1},
                    {'id': 'te2', 'y_true': 0, 'y_pred': 0},
                    {'id': 'te3', 'y_true': 1, 'y_pred': 1},
                    {'id': 'te4', 'y_true': 0, 'y_pred': 1},
                ],
                'reported_accuracy': 0.75,
                'reported_accuracy_decimals': 1,
                'sites': ['site-A'],
            },
            'references': [],
        }
        # Give clean references directly inside a custom review with 0 open findings
        full_doc_with_ref = {
            **full_doc,
            'references': [
                {
                    'id': 'R1',
                    'title': 'Reproducible Benchmark Guidelines',
                    'doi': '10.1000/demo.2026.001',
                    'paragraph_id': 'P2',
                }
            ],
        }
        clean_review = review(full_doc)
        # No references -> 0 open findings on full_doc; mark references dim separately
        res_clean = evaluate_submission_readiness(full_doc, clean_review)
        by_clean = {d['id']: d for d in res_clean['dimensions']}
        self.assertEqual(by_clean['open_findings_closure']['status'], 'pass')
        self.assertEqual(by_clean['sample_size_consistency']['status'], 'pass')
        self.assertEqual(by_clean['statistical_recomputation']['status'], 'pass')
        self.assertEqual(by_clean['table_prose_consistency']['status'], 'pass')
        self.assertEqual(by_clean['figure_table_references']['status'], 'pass')
        self.assertEqual(by_clean['reproducibility_details']['status'], 'pass')
        self.assertEqual(by_clean['data_code_availability']['status'], 'pass')
        self.assertEqual(by_clean['ethics_irb_statement']['status'], 'pass')
        self.assertEqual(by_clean['conflict_of_interest']['status'], 'pass')
        self.assertEqual(by_clean['author_contributions']['status'], 'pass')

        # With clean DOI+title reference & 0 open findings
        res_all_pass = evaluate_submission_readiness(
            full_doc_with_ref,
            {**clean_review, 'findings': []},
            revision={'items': [{'id': 'rev1', 'needs_recheck': False}]},
        )
        self.assertEqual(res_all_pass['summary']['pass_count'], 12)
        self.assertEqual(res_all_pass['summary']['attention_count'], 0)
        self.assertEqual(res_all_pass['summary']['missing_declaration_count'], 0)

        # Duplicate DOI & dangling figure reference detection
        broken_doc = {
            'manuscript': {
                'title': 'Broken References Test',
                'claim_scope': 'local',
                'paragraphs': [
                    {'id': 'P1', 'text': 'As shown in Figure 9 and Table 4, results vary.'},
                ],
            },
            'experiment': {'train_ids': [], 'test_rows': [], 'sites': []},
            'references': [
                {'id': 'R1', 'title': 'Paper A', 'doi': '10.1000/dup.1', 'paragraph_id': 'P1'},
                {'id': 'R2', 'title': 'Paper A', 'doi': '10.1000/dup.1', 'paragraph_id': 'P1'},
            ],
        }
        res_broken = evaluate_submission_readiness(broken_doc)
        b_broken = {d['id']: d for d in res_broken['dimensions']}
        self.assertEqual(b_broken['figure_table_references']['status'], 'attention')
        self.assertEqual(b_broken['reference_metadata_completeness']['status'], 'attention')
        self.assertEqual(b_broken['table_prose_consistency']['status'], 'not_applicable')

        with self.assertRaises(ValueError):
            evaluate_submission_readiness({})


if __name__ == '__main__':
    unittest.main()
