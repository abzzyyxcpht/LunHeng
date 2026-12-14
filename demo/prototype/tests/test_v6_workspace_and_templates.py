"""Unit tests for V6 Venue Templates, Project Isolation Timeline/Annotations, and Frontend JS.

Covers:
  - Strict Project A vs Project B isolation across timeline events, paragraph annotations,
    project settings, custom venue templates, linked sessions, and agent tasks (ZERO leakage).
  - Safe additive coexistence with V5 ProjectWorkspaceStore in SQLite WAL mode.
  - All built-in venue templates carry explicit source, version, updated_at, and
    template_authority == 'reference_guide' (never pretending official publisher endorsement).
  - Custom venue template CRUD & 5-state gap evaluation on bundled QASPER (mutated vs repaired)
    and synthetic manuscripts hitting all 5 explicit states.
  - Dependency-ordered 4-phase Action Plan generation with explicit effort_is_estimate: True
    and estimate_notice == '预估工作量（仅供参考，非实际耗时）'.
  - `node --check` syntax verification and V5/V6 design-system invariants on
    `v6_workspace_hub.js` and `v6_reader_max.js`.
"""
from __future__ import annotations

from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import tempfile
import unittest

from prototype.engine import review, sample_input
from prototype.ingest import ingest_document
from prototype.project_timeline import (
    DEFAULT_TEMPLATE_ID,
    SCHEMA as WORKSPACE_V6_SCHEMA,
    ProjectContextStore,
)
from prototype.projects_store import ProjectWorkspaceStore
from prototype.session_store import SessionStore
from prototype.task_planner import ResearchTaskStore
from prototype.venue_templates import (
    ACTION_PLAN_SCHEMA,
    BUILTIN_TEMPLATES,
    ESTIMATE_NOTICE,
    SCHEMA as VENUE_SCHEMA,
    VALID_GAP_STATUSES,
    VenueTemplateStore,
    evaluate_venue_gap_analysis,
    generate_submission_action_plan,
)

DEMO_ROOT = Path(__file__).resolve().parents[2]
WEB_DIR = DEMO_ROOT / 'prototype' / 'web'
V6_WORKSPACE_JS = WEB_DIR / 'v6_workspace_hub.js'
V6_READER_MAX_JS = WEB_DIR / 'v6_reader_max.js'

REAL_SOURCES = DEMO_ROOT / 'prototype' / 'data' / 'real_sources'
QASPER_MUTATED = REAL_SOURCES / 'dev' / '2105-03011' / 'mutated.zip'
QASPER_REPAIRED = REAL_SOURCES / 'dev' / '2105-03011' / 'repaired.zip'


def _ingest_zip(path: Path) -> dict:
    return ingest_document(path.name, path.read_bytes())['document']


def _make_synthetic_doc(*, with_tables: bool = False, include_statements: bool = False, long_abstract: bool = False) -> dict:
    abs_text = (
        'Background: We study reproducible evaluation in clinical NLP. '
        'Methods: We train a baseline classifier on 400 examples and evaluate on 100 test cases. '
        'Results: Our model achieves 88.0% accuracy on the held-out test set. '
        'Conclusion: Careful verification prevents reporting drift.'
    )
    if long_abstract:
        abs_text = ' '.join(['word'] * 260)

    paragraphs = [
        {'id': 'p1', 'kind': 'heading', 'text': 'Abstract'},
        {'id': 'p2', 'kind': 'paragraph', 'text': abs_text},
        {'id': 'p3', 'kind': 'heading', 'text': '1. Introduction'},
        {'id': 'p4', 'kind': 'paragraph', 'text': 'We propose a lightweight verification pipeline [1].'},
        {'id': 'p5', 'kind': 'heading', 'text': '2. Methods and Experiments'},
        {
            'id': 'p6',
            'kind': 'paragraph',
            'text': 'Our benchmark dataset uses a train/validation/test split evaluated with F1-score and accuracy.',
        },
        {'id': 'p7', 'kind': 'heading', 'text': '3. Conclusion'},
        {'id': 'p8', 'kind': 'paragraph', 'text': 'In conclusion, our findings demonstrate reliable consistency.'},
    ]
    if with_tables:
        paragraphs.append({
            'id': 't1',
            'kind': 'table',
            'text': 'Table 1: Main results. Accuracy 88.0%.',
            'table': {'number': '1', 'headers': ['Model', 'Accuracy'], 'rows': [['Ours', '88.0%']]},
        })
    if include_statements:
        paragraphs.extend([
            {'id': 'p9', 'kind': 'heading', 'text': 'Limitations'},
            {'id': 'p10', 'kind': 'paragraph', 'text': 'Limitations include small single-center cohorts.'},
            {
                'id': 'p11',
                'kind': 'paragraph',
                'text': (
                    'Ethics approval was granted by the Institutional Review Board (IRB-2026-01). '
                    'Data and code are publicly available at https://github.com/example/lunheng-study. '
                    'Conflict of Interest: The authors declare no competing interests. Funded by Grant No. 12345. '
                    'Author Contributions: A.B. designed the study and wrote the manuscript. '
                    'ClinicalTrials registration NCT00001234.'
                ),
            },
        ])
    return {
        'manuscript': {'title': 'Synthetic Study on Reproducible Verification', 'paragraphs': paragraphs},
        'experiment': {'sites': ['Site-A'], 'train_ids': [], 'test_rows': [], 'reported_accuracy': None},
        'references': [
            {
                'id': 'r1',
                'title': 'Reproducible Science Benchmarks',
                'authors': ['Alice Smith'],
                'year': 2025,
                'doi': '10.1000/repro.2025.01',
            }
        ],
    }


class ProjectIsolationAndTimelineTests(unittest.TestCase):
    def test_strict_project_a_vs_project_b_isolation_across_all_v6_stores(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            db_path = tmp_dir / 'projects.sqlite3'
            sess_path = tmp_dir / 'sessions.sqlite3'
            task_path = tmp_dir / 'agent_tasks.sqlite3'

            # Coexistence: initialize V5 ProjectWorkspaceStore + V6 Context & VenueTemplate stores on same DB
            v5_store = ProjectWorkspaceStore(db_path)
            ctx_store = ProjectContextStore(db_path)
            tpl_store = VenueTemplateStore(db_path)

            conn = sqlite3.connect(db_path)
            try:
                mode = conn.execute('PRAGMA journal_mode').fetchone()[0]
            finally:
                conn.close()
            self.assertEqual(str(mode).lower(), 'wal')

            proj_a = v5_store.create_project('Project Alpha (Nature)', venue_target='Nature Medicine')
            proj_b = v5_store.create_project('Project Beta (ACL)', venue_target='ACL 2026')
            pid_a, pid_b = proj_a['id'], proj_b['id']

            # 1. Timeline events isolation + filtering by module/actor/since
            ev_a1 = ctx_store.record_timeline_event(
                pid_a, 'review_run', 'review', 'track_a', 'Alpha Track A pre-review',
                {'confirmed': 2}, manuscript_title='Alpha Draft', created_at='2026-12-01T10:00:00+00:00',
            )
            ev_a2 = ctx_store.record_timeline_event(
                pid_a, 'agent_plan_dispatched', 'agent', 'v6_agent', 'Alpha agent run',
                {'task_id': 'task_alpha_001'}, manuscript_title='Alpha Draft', created_at='2026-12-02T10:00:00+00:00',
            )
            ev_b1 = ctx_store.record_timeline_event(
                pid_b, 'author_milestone', 'author_note', 'author', 'Beta milestone',
                {'task_id': 'task_beta_001'}, manuscript_title='Beta Draft', created_at='2026-12-03T10:00:00+00:00',
            )

            a_events = ctx_store.list_timeline_events(pid_a)
            b_events = ctx_store.list_timeline_events(pid_b)
            self.assertEqual({e['event_id'] for e in a_events}, {ev_a1['event_id'], ev_a2['event_id']})
            self.assertEqual({e['event_id'] for e in b_events}, {ev_b1['event_id']})

            # Filter by module, actor, and since
            self.assertEqual(len(ctx_store.list_timeline_events(pid_a, module='agent')), 1)
            self.assertEqual(len(ctx_store.list_timeline_events(pid_a, actor='track_a')), 1)
            self.assertEqual(len(ctx_store.list_timeline_events(pid_a, since='2026-12-02T00:00:00+00:00')), 1)
            self.assertEqual(ctx_store.list_timeline_events(pid_b, module='review'), [])

            # Empty project_id MUST raise ValueError (never dump cross-project events)
            with self.assertRaises(ValueError):
                ctx_store.list_timeline_events('')

            # 2. Paragraph annotations isolation (read / update / delete boundaries)
            ann_a = ctx_store.add_annotation(
                pid_a, 'p2', 'Alpha private note on p2', manuscript_key='Alpha#8', quote_text='92.4%', tag='doubt',
            )
            ann_b = ctx_store.add_annotation(
                pid_b, 'p2', 'Beta private note on p2', manuscript_key='Alpha#8', quote_text='88.0%', tag='todo',
            )

            self.assertEqual([a['annotation_id'] for a in ctx_store.list_annotations(pid_a)], [ann_a['annotation_id']])
            self.assertEqual([a['annotation_id'] for a in ctx_store.list_annotations(pid_b)], [ann_b['annotation_id']])

            # Project B CANNOT update or delete Project A's annotation even with exact annotation_id!
            with self.assertRaises(ValueError):
                ctx_store.update_annotation(pid_b, ann_a['annotation_id'], note_text='tampered')
            self.assertFalse(ctx_store.delete_annotation(pid_b, ann_a['annotation_id']))
            self.assertEqual(len(ctx_store.list_annotations(pid_a)), 1)

            # Project A CAN update and delete its own annotation
            updated_a = ctx_store.update_annotation(pid_a, ann_a['annotation_id'], note_text='Alpha verified note', tag='evidence')
            self.assertEqual(updated_a['note_text'], 'Alpha verified note')
            self.assertEqual(updated_a['tag'], 'evidence')

            # 3. Project settings isolation
            self.assertEqual(ctx_store.get_project_settings(pid_a)['active_template_id'], DEFAULT_TEMPLATE_ID)
            ctx_store.update_project_settings(pid_a, active_template_id='nature_portfolio_ref_v1', deadline_iso='2026-12-25')
            ctx_store.update_project_settings(pid_b, active_template_id='acl_arr_nlp_ref_v1', deadline_iso='2027-01-15')
            self.assertEqual(ctx_store.get_project_settings(pid_a)['active_template_id'], 'nature_portfolio_ref_v1')
            self.assertEqual(ctx_store.get_project_settings(pid_b)['active_template_id'], 'acl_arr_nlp_ref_v1')
            self.assertEqual(ctx_store.get_project_settings(pid_a)['deadline_iso'], '2026-12-25')
            self.assertEqual(ctx_store.get_project_settings(pid_b)['deadline_iso'], '2027-01-15')

            # 4. Custom templates strict project isolation
            tpl_a = tpl_store.create_custom_template(
                name='Alpha Lab Nature Checklist',
                project_id=pid_a,
                max_words=4500,
                required_statements=['ethics_irb', 'ClinicalTrials'],
            )
            tpl_b = tpl_store.create_custom_template(
                name='Beta Lab ACL Checklist',
                project_id=pid_b,
                max_words=7500,
                required_statements=['limitations'],
            )
            a_tpl_ids = {t['id'] for t in tpl_store.list_templates(project_id=pid_a)}
            b_tpl_ids = {t['id'] for t in tpl_store.list_templates(project_id=pid_b)}
            unscoped_ids = {t['id'] for t in tpl_store.list_templates(project_id=None)}
            self.assertIn(tpl_a['id'], a_tpl_ids)
            self.assertNotIn(tpl_b['id'], a_tpl_ids)
            self.assertIn(tpl_b['id'], b_tpl_ids)
            self.assertNotIn(tpl_a['id'], b_tpl_ids)
            self.assertNotIn(tpl_a['id'], unscoped_ids)
            self.assertNotIn(tpl_b['id'], unscoped_ids)
            self.assertIsNone(tpl_store.get_template(tpl_a['id'], project_id=pid_b))
            self.assertFalse(tpl_store.delete_custom_template(tpl_a['id'], project_id=pid_b))

            # 5. Linked sessions, checklist, and agent tasks strict overview isolation
            sess_store = SessionStore(sess_path)
            doc_a = sample_input()
            rev_a = review(doc_a)
            sid_a = sess_store.save({'review': rev_a, 'history': [rev_a]})
            v5_store.link_session(pid_a, sid_a, manuscript_title='Alpha Draft', role_label='primary')
            v5_store.add_checklist_item(pid_a, 'Alpha checklist item', category='compliance')
            v5_store.add_checklist_item(pid_b, 'Beta checklist item', category='formatting')

            task_store = ResearchTaskStore(task_path)
            task_store.create_task(
                'Alpha goal', 'Alpha Draft',
                {'project_id': pid_a, 'steps': [{'step_id': 's1', 'status': 'completed'}]},
                task_id='task_alpha_001', status='completed',
            )
            task_store.create_task(
                'Beta goal', 'Beta Draft',
                {'project_id': pid_b, 'steps': [{'step_id': 's1', 'status': 'pending'}]},
                task_id='task_beta_001', status='planned',
            )

            ov_a = ctx_store.get_project_overview(pid_a, session_store=sess_store, task_db_path=task_path)
            ov_b = ctx_store.get_project_overview(pid_b, session_store=sess_store, task_db_path=task_path)

            self.assertEqual(ov_a['schema'], WORKSPACE_V6_SCHEMA)
            self.assertTrue(ov_a['isolation_verified'])
            self.assertEqual([s['session_id'] for s in ov_a['sessions']], [sid_a])
            self.assertEqual(ov_b['sessions'], [])
            self.assertGreater(ov_a['pending_issues']['session_confirmed_count'], 0)
            self.assertEqual(ov_b['pending_issues']['session_confirmed_count'], 0)
            self.assertEqual([c['title'] for c in ov_a['pending_issues']['checklist_pending']], ['Alpha checklist item'])
            self.assertEqual([c['title'] for c in ov_b['pending_issues']['checklist_pending']], ['Beta checklist item'])
            self.assertEqual([t['task_id'] for t in ov_a['active_tasks']], ['task_alpha_001'])
            self.assertEqual([t['task_id'] for t in ov_b['active_tasks']], ['task_beta_001'])
            self.assertEqual([t['id'] for t in ov_a['custom_templates']], [tpl_a['id']])
            self.assertEqual([t['id'] for t in ov_b['custom_templates']], [tpl_b['id']])

            # Delete Project A annotation and verify clean removal
            self.assertTrue(ctx_store.delete_annotation(pid_a, ann_a['annotation_id']))
            self.assertEqual(ctx_store.list_annotations(pid_a), [])
            # Project B annotation unaffected
            self.assertEqual(len(ctx_store.list_annotations(pid_b)), 1)

            # Purge Project A context leaves Project B 100% intact
            purged = ctx_store.purge_project_context(pid_a)
            self.assertGreaterEqual(purged['timeline_deleted'], 2)
            self.assertEqual(purged['settings_deleted'], 1)
            self.assertEqual(purged['custom_templates_deleted'], 1)
            self.assertEqual(ctx_store.list_timeline_events(pid_a), [])
            self.assertEqual(len(ctx_store.list_timeline_events(pid_b)), 1)
            self.assertEqual(len(ctx_store.list_annotations(pid_b)), 1)
            self.assertEqual(ctx_store.get_project_settings(pid_b)['active_template_id'], 'acl_arr_nlp_ref_v1')

    def test_cross_project_custom_template_gap_evaluation_is_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / 'projects.sqlite3'
            store = VenueTemplateStore(db_path)
            tpl_a = store.create_custom_template(name='Secret Lab A', project_id='prj_A')
            doc = _make_synthetic_doc()

            # Project A can evaluate its custom template
            res_a = evaluate_venue_gap_analysis(doc, template_id=tpl_a['id'], project_id='prj_A', db_path=db_path)
            self.assertEqual(res_a['template']['id'], tpl_a['id'])

            # Project B MUST NOT be able to access Project A's custom template
            with self.assertRaises(ValueError):
                evaluate_venue_gap_analysis(doc, template_id=tpl_a['id'], project_id='prj_B', db_path=db_path)

            # Unknown template ID raises ValueError cleanly
            with self.assertRaises(ValueError):
                evaluate_venue_gap_analysis(doc, template_id='nonexistent_tpl', db_path=db_path)

    def test_action_plan_handles_zero_actionable_gaps_cleanly(self):
        fake_clean_gap = {
            'template': {'id': 'generic_preprint_v1', 'name': '通用基线', 'template_authority': 'reference_guide'},
            'manuscript_title': 'Clean Manuscript',
            'gaps': [
                {'requirement_id': 'r1', 'category': 'structure', 'title': 'OK', 'status': 'satisfied', 'severity': 'major', 'basis': {}},
                {'requirement_id': 'r2', 'category': 'consistency', 'title': 'N/A', 'status': 'not_applicable', 'severity': 'minor', 'basis': {}},
            ],
        }
        plan = generate_submission_action_plan(fake_clean_gap)
        self.assertEqual(plan['total_steps'], 0)
        self.assertEqual(plan['total_estimated_minutes'], 0)
        self.assertTrue(plan['effort_is_estimate'])
        self.assertEqual(plan['estimate_notice'], ESTIMATE_NOTICE)
        self.assertEqual(len(plan['phases']), 4)


class VenueTemplatesAndActionPlanTests(unittest.TestCase):
    def test_builtin_templates_authority_and_metadata_honesty(self):
        expected_ids = {'generic_preprint_v1', 'nature_portfolio_ref_v1', 'acl_arr_nlp_ref_v1'}
        self.assertEqual(set(BUILTIN_TEMPLATES.keys()), expected_ids)

        for tid, tpl in BUILTIN_TEMPLATES.items():
            self.assertEqual(tpl['id'], tid)
            self.assertTrue(str(tpl.get('source') or '').strip(), f'{tid} missing source')
            self.assertTrue(str(tpl.get('version') or '').strip(), f'{tid} missing version')
            self.assertTrue(str(tpl.get('updated_at') or '').strip(), f'{tid} missing updated_at')
            self.assertEqual(tpl['template_authority'], 'reference_guide')
            self.assertIn('非', tpl['authority_label'])
            self.assertGreaterEqual(len(tpl['requirements']), 10)

        with tempfile.TemporaryDirectory() as tmp:
            store = VenueTemplateStore(Path(tmp) / 'projects.sqlite3')
            with self.assertRaises(ValueError):
                store.update_custom_template('nature_portfolio_ref_v1', name='Spoof')
            self.assertFalse(store.delete_custom_template('acl_arr_nlp_ref_v1'))

    def test_qasper_mutated_vs_repaired_gap_analysis_and_action_plan(self):
        if not QASPER_MUTATED.is_file() or not QASPER_REPAIRED.is_file():
            self.skipTest('Bundled QASPER fixtures not available')

        doc_mut = _ingest_zip(QASPER_MUTATED)
        doc_rep = _ingest_zip(QASPER_REPAIRED)

        for tid in ('generic_preprint_v1', 'nature_portfolio_ref_v1', 'acl_arr_nlp_ref_v1'):
            gap_mut = evaluate_venue_gap_analysis(doc_mut, template_id=tid)
            gap_rep = evaluate_venue_gap_analysis(doc_rep, template_id=tid)

            self.assertEqual(gap_mut['schema'], VENUE_SCHEMA)
            self.assertFalse(gap_mut['llm_called'])
            self.assertFalse(gap_mut['network_called'])
            self.assertEqual(gap_mut['template']['template_authority'], 'reference_guide')

            by_req_mut = {g['requirement_id']: g for g in gap_mut['gaps']}
            by_req_rep = {g['requirement_id']: g for g in gap_rep['gaps']}

            for g in gap_mut['gaps']:
                self.assertIn(g['status'], VALID_GAP_STATUSES)
                self.assertIn('summary', g['basis'])
                self.assertIn('locators', g['basis'])
                self.assertIn('suggested_ticket_payload', g)

            # Mutated QASPER has table-prose mismatch -> unsatisfied; repaired -> satisfied
            self.assertEqual(by_req_mut['table_prose_numeric_consistency']['status'], 'unsatisfied')
            self.assertEqual(by_req_rep['table_prose_numeric_consistency']['status'], 'satisfied')

        # Verify Action Plan dependency DAG & estimate labeling on ACL/ARR mutated QASPER
        acl_gap = evaluate_venue_gap_analysis(doc_mut, template_id='acl_arr_nlp_ref_v1')
        plan = generate_submission_action_plan(acl_gap)
        self.assertEqual(plan['schema'], ACTION_PLAN_SCHEMA)
        self.assertTrue(plan['effort_is_estimate'])
        self.assertEqual(plan['estimate_notice'], ESTIMATE_NOTICE)
        self.assertEqual(len(plan['phases']), 4)
        self.assertGreater(plan['total_steps'], 0)

        seen_ids: set[str] = set()
        for step in plan['steps']:
            self.assertTrue(step['effort_is_estimate'])
            self.assertEqual(step['estimate_notice'], ESTIMATE_NOTICE)
            self.assertGreater(step['estimated_effort_minutes'], 0)
            self.assertTrue(step['suggested_agent_goal'].strip())
            for dep in step['depends_on']:
                self.assertIn(dep, seen_ids, f'Dependency {dep} must appear earlier than {step["step_id"]}')
            seen_ids.add(step['step_id'])

    def test_custom_template_crud_and_all_five_gap_states_on_synthetic_manuscripts(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / 'projects.sqlite3'
            store = VenueTemplateStore(db_path)

            created = store.create_custom_template(
                name='Custom BioNLP Checklist',
                project_id='prj_custom_1',
                max_words=1000,
                abstract_max_words=200,
                abstract_structure='structured',
                required_statements=['ethics_irb', 'data_code_availability', 'limitations', 'reproducibility', 'ClinicalTrials'],
                citation_style='numeric',
                supplementary_requirements=['Code archive zip', 'Statistical appendix'],
            )
            self.assertEqual(created['template_authority'], 'user_custom')
            self.assertEqual(created['constraints']['abstract_max_words'], 200)

            updated = store.update_custom_template(
                created['id'],
                project_id='prj_custom_1',
                abstract_max_words=180,
                version='1.1',
            )
            self.assertEqual(updated['constraints']['abstract_max_words'], 180)
            self.assertEqual(updated['version'], '1.1')

            # Evaluate synthetic doc without tables and with long abstract -> exercises all 5 states!
            doc_no_tbl = _make_synthetic_doc(with_tables=False, include_statements=False, long_abstract=True)
            gap = evaluate_venue_gap_analysis(
                doc_no_tbl,
                template_id=updated['id'],
                project_id='prj_custom_1',
                db_path=db_path,
            )
            statuses = {g['status'] for g in gap['gaps']}
            # Verify all 5 distinct statuses appear across realistic evaluations
            self.assertIn('satisfied', statuses)           # objective_conclusion / manuscript_word_limit / citation_style
            self.assertIn('unsatisfied', statuses)         # abstract_length / ethics_irb / ClinicalTrials
            self.assertIn('partially_satisfied', statuses)  # reproducibility_essentials (partial facets)
            self.assertIn('needs_verification', statuses)  # statistical_recomputation / sample_size (no CSV)
            self.assertIn('not_applicable', statuses)      # table_prose_numeric_consistency (no tables)

            # Evaluate complete doc with all statements & structured abstract -> custom keyword satisfied
            doc_full = _make_synthetic_doc(with_tables=True, include_statements=True, long_abstract=False)
            gap_full = evaluate_venue_gap_analysis(
                doc_full,
                custom_template={
                    'name': 'Inline Adhoc Template',
                    'abstract_max_words': 200,
                    'abstract_structure': 'structured',
                    'required_statements': ['ethics_irb', 'data_code_availability', 'limitations', 'ClinicalTrials'],
                },
            )
            self.assertEqual(gap_full['template']['template_authority'], 'user_custom')
            by_id = {g['requirement_id']: g for g in gap_full['gaps']}
            self.assertEqual(by_id['ethics_irb']['status'], 'satisfied')
            self.assertEqual(by_id['data_code_availability']['status'], 'satisfied')
            self.assertEqual(by_id['limitations_discussion']['status'], 'satisfied')
            self.assertEqual(by_id['abstract_structure_check']['status'], 'satisfied')
            self.assertEqual(by_id['custom_stmt_clinicaltrials']['status'], 'satisfied')

            # Cleanup custom template
            self.assertTrue(store.delete_custom_template(created['id'], project_id='prj_custom_1'))
            self.assertIsNone(store.get_template(created['id'], project_id='prj_custom_1'))


class V6FrontendSyntaxAndDesignInvariantsTests(unittest.TestCase):
    def test_node_syntax_check_on_v6_workspace_and_reader_scripts(self):
        self.assertTrue(V6_WORKSPACE_JS.is_file(), 'Missing v6_workspace_hub.js')
        self.assertTrue(V6_READER_MAX_JS.is_file(), 'Missing v6_reader_max.js')
        node_bin = shutil.which('node')
        if not node_bin:
            self.skipTest('node binary not found on PATH')

        for js_path in (V6_WORKSPACE_JS, V6_READER_MAX_JS):
            res = subprocess.run(
                [node_bin, '--check', str(js_path)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(
                res.returncode,
                0,
                f'node --check failed for {js_path.name}: {res.stderr or res.stdout}',
            )

    def test_v6_scripts_obey_design_system_invariants_and_exports(self):
        for js_path in (V6_WORKSPACE_JS, V6_READER_MAX_JS):
            src = js_path.read_text(encoding='utf-8')
            css_match = re.search(r'style\.textContent\s*=\s*`([^`]*)`', src, flags=re.S)
            self.assertIsNotNone(css_match, f'{js_path.name} should inject scoped token-only styles')
            css = re.sub(r'/\*.*?\*/', '', css_match.group(1), flags=re.S)

            # Zero border-left / border-inline-start
            self.assertNotRegex(
                css,
                r'border-(?:left|inline-start)(?:-color|-style|-width)?\s*:',
                f'{js_path.name} must not use border-left or border-inline-start',
            )
            # Zero font-weight > 600
            self.assertNotRegex(
                css,
                r'(?:font|font-weight)\s*:\s*(?:[^;{}]*?\s)?(?:650|700|800|900|bold|bolder)\b',
                f'{js_path.name} must not use font-weight > 600',
            )
            # Zero negative letter-spacing
            self.assertNotRegex(
                css,
                r'letter-spacing\s*:\s*-',
                f'{js_path.name} must not use negative letter-spacing',
            )
            # Zero hardcoded hex colors inside CSS (ignore ID selectors like #v6-...)
            hex_values = re.findall(r':\s*[^;{}]*?(#[0-9a-fA-F]{3,8})\b', css)
            self.assertEqual(
                hex_values,
                [],
                f'{js_path.name} CSS must only use CSS variables, found hex colors: {hex_values}',
            )

        ws_src = V6_WORKSPACE_JS.read_text(encoding='utf-8')
        self.assertIn('window.lunhengV6Workspace', ws_src)
        self.assertIn('/api/v6/venue-templates', ws_src)
        self.assertIn('/api/v6/venue-gap-analysis', ws_src)
        self.assertIn('/api/v6/project-timeline', ws_src)
        self.assertIn('/api/v6/project-context', ws_src)
        self.assertIn('预估工作量（仅供参考，非实际耗时）', ws_src)

        rm_src = V6_READER_MAX_JS.read_text(encoding='utf-8')
        self.assertIn('window.lunhengV6ReaderMax', rm_src)
        self.assertIn('v6-selection-popover', rm_src)
        self.assertIn('/api/v6/annotations', rm_src)
        for label in ('创建问题工单', '查询关联证据', '发起一致性核查', '添加批注', '复制带坐标引文'):
            self.assertIn(label, rm_src)


if __name__ == '__main__':
    unittest.main()
