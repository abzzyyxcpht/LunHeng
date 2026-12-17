# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Comprehensive tests for V8 Round 2 Direction F Backend (Ticket V2 Lifecycle Engine)
and Section 10 Product Innovations (`ticket_workflow_v2.py` & `research_innovations_v2.py`).
"""
from __future__ import annotations

from pathlib import Path
import sqlite3
import tempfile
import unittest

from prototype.research_innovations_v2 import (
    SCHEMA_INNOVATIONS_V2,
    VALID_AUTHOR_ACTIONS_V2,
    VALID_RULE_EFFECTIVENESS_V2,
    ResearchDecisionMemoryStore,
    build_explainable_decision_card,
    compute_scientific_revision_impact,
    evaluate_submission_readiness_v2,
)
from prototype.ticket_workflow_v2 import (
    ALLOWED_TRANSITIONS_V2,
    FINALIZING_STATES,
    NON_CLOSING_ACTORS,
    SCHEMA_TICKET_V2,
    TICKET_STATES_V2,
    EpistemicPermissionError,
    EvidenceRequiredError,
    InvalidTransitionError,
    TicketWorkflowStoreV2,
    UnsafeUndoError,
    aggregate_and_cluster_tickets,
    create_ticket,
    list_tickets,
    submit_revision_and_recheck,
    transition_ticket,
    undo_last_transition,
    verify_ticket_audit_chain,
)


def _sample_manuscript_v1() -> dict:
    return {
        'manuscript': {
            'title': 'Multicenter Cohort Evaluation of Biomarker X in Acute Care',
            'paragraphs': [
                {
                    'id': 'p1',
                    'section': 'Abstract',
                    'text': 'Background: Biomarker X is evaluated across 120 patients. Results: Biomarker X achieves accuracy 0.95 (p = 0.012) and proves causal improvement in survival.',
                },
                {
                    'id': 'p2',
                    'section': 'Introduction',
                    'text': 'Prior studies [1, 2] investigated inflammatory markers in emergency cohorts with mixed outcomes.',
                },
                {
                    'id': 'p3',
                    'section': 'Methods',
                    'text': 'We conducted a retrospective observational study with n = 120 patients using random train/test split and logistic regression.',
                },
                {
                    'id': 'p4',
                    'section': 'Results',
                    'text': 'As shown in Figure 1, Biomarker X achieved accuracy 0.95 (95% CI: 0.88-0.99, p = 0.012) compared with baseline [3].',
                },
                {
                    'id': 'p5',
                    'section': 'Discussion',
                    'text': 'Our observational analysis proves that Biomarker X causally reduces mortality across all hospital settings.',
                },
                {
                    'id': 'p6',
                    'section': 'Limitations',
                    'text': 'Single-center retrospective design and modest sample size limit generalizability.',
                },
            ],
        }
    }


def _sample_manuscript_v2_targeted_edit() -> dict:
    doc = _sample_manuscript_v1()
    # Edit ONLY p4 (Results: numeric accuracy + Figure 1 + citation [4]) and p5 (Discussion: tone down causal language).
    # Leave p2 (Introduction) and p6 (Limitations) completely untouched!
    doc['manuscript']['paragraphs'][3]['text'] = (
        'As shown in Figure 1, Biomarker X achieved accuracy 0.89 (95% CI: 0.82-0.94, p = 0.021) '
        'compared with baseline [3] and external cohort [4].'
    )
    doc['manuscript']['paragraphs'][4]['text'] = (
        'Our observational analysis suggests an association between Biomarker X and lower observed mortality '
        'within the studied cohort, warranting prospective validation.'
    )
    return doc


class TestTicketWorkflowV2(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / 'v8_workspace_v2.sqlite3'
        self.store = TicketWorkflowStoreV2(self.db_path)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_exact_11_states_and_transition_matrix_consistency(self) -> None:
        expected_11 = (
            'Detected',
            'Evidence Pending',
            'Under Review',
            'Counter Review',
            'Awaiting Author',
            'Revision Submitted',
            'Rechecking',
            'Resolved',
            'Unresolved',
            'Rejected with Evidence',
            'Deferred',
        )
        self.assertEqual(TICKET_STATES_V2, expected_11)
        self.assertEqual(len(TICKET_STATES_V2), 11)
        self.assertEqual(set(ALLOWED_TRANSITIONS_V2.keys()), set(TICKET_STATES_V2))
        for src, targets in ALLOWED_TRANSITIONS_V2.items():
            self.assertTrue(len(targets) > 0, f'State {src} has no outgoing transitions')
            for dst in targets:
                self.assertIn(dst, TICKET_STATES_V2)

        # Verify WAL mode is active on SQLite DB
        conn = sqlite3.connect(self.db_path)
        try:
            mode = conn.execute('PRAGMA journal_mode').fetchone()[0]
            self.assertEqual(str(mode).lower(), 'wal')
        finally:
            conn.close()

    def test_full_11_state_traversal_and_complete_data_model(self) -> None:
        t = self.store.create_ticket(
            project_id='proj_alpha',
            manuscript_key='ms_01',
            title='Accuracy mismatch between Results and Table 1',
            risk_level='critical',
            status='Detected',
            section='Results',
            paragraph_id='p4',
            verbatim_quote='Biomarker X achieved accuracy 0.95 (95% CI: 0.88-0.99, p = 0.012)',
            triggered_rules=['STAT:NUMERIC_CONFLICT', 'FIG:VALUE_MISMATCH'],
            supporting_evidence=[{'paragraph_id': 'p4', 'quote': 'accuracy 0.95'}],
            counter_evidence=[],
            expert_opinions=[{'expert_role': 'statistical_methodologist', 'stance': 'confirm', 'summary': '0.95 vs 0.89 conflict'}],
            uncertainty='Raw patient-level confusion matrix not attached.',
            revision_suggestion='Align prose accuracy with recalculated Figure 1 value (0.89).',
            evidence_verification_required=True,
            requires_author_confirmation=True,
        )
        self.assertEqual(t['schema'], SCHEMA_TICKET_V2)
        for required_field in (
            'ticket_id', 'project_id', 'manuscript_key', 'title', 'risk_level', 'status',
            'section', 'paragraph_id', 'verbatim_quote', 'triggered_rules',
            'supporting_evidence', 'counter_evidence', 'expert_opinions', 'uncertainty',
            'revision_suggestion', 'author_revision_text', 'author_response',
            'recheck_result', 'evidence_verification_required', 'requires_author_confirmation',
            'dependencies', 'cluster_id', 'revision_diff', 'version_history',
            'created_at', 'updated_at',
        ):
            self.assertIn(required_field, t)

        tid = t['ticket_id']
        visited = {t['status']}

        # Detected -> Evidence Pending -> Under Review -> Counter Review -> Awaiting Author
        t = self.store.transition_ticket(tid, 'Evidence Pending', actor='system', note='Need table cross-check')
        visited.add(t['status'])
        t = self.store.transition_ticket(tid, 'Under Review', actor='reviewer', note='Reviewing numeric evidence')
        visited.add(t['status'])
        t = self.store.transition_ticket(tid, 'Counter Review', actor='agent', note='Independent counter-review check')
        visited.add(t['status'])
        t = self.store.transition_ticket(tid, 'Awaiting Author', actor='system', note='Escalated to author')
        visited.add(t['status'])

        # Visit Deferred and return to Awaiting Author
        t = self.store.transition_ticket(tid, 'Deferred', actor='author', note='Waiting for co-author lab notebook')
        visited.add(t['status'])
        t = self.store.transition_ticket(tid, 'Awaiting Author', actor='author', note='Lab notebook received')

        # Visit Rejected with Evidence and reopen to Awaiting Author
        t = self.store.transition_ticket(
            tid,
            'Rejected with Evidence',
            actor='author',
            note='Initially thought it was a different subgroup',
            rejection_evidence={'source': 'lab_log_v1', 'detail': 'Subgroup B had 0.95'},
        )
        visited.add(t['status'])
        t = self.store.transition_ticket(tid, 'Awaiting Author', actor='author', note='Subgroup B was not in Figure 1; fixing text')

        # Visit Revision Submitted -> Rechecking -> Unresolved
        t = self.store.transition_ticket(tid, 'Revision Submitted', actor='author', note='Draft revision 1')
        visited.add(t['status'])
        t = self.store.transition_ticket(tid, 'Rechecking', actor='system', note='Running deterministic recheck 1')
        visited.add(t['status'])
        t = self.store.transition_ticket(
            tid,
            'Unresolved',
            actor='system',
            note='Still mismatched in draft 1',
            recheck_receipt={'passed': False, 'evidence_verified': False},
        )
        visited.add(t['status'])

        # Unresolved -> Revision Submitted -> Rechecking -> Resolved (with real verified receipt + author confirmation)
        t = self.store.transition_ticket(tid, 'Revision Submitted', actor='author', note='Final corrected revision 2')
        t = self.store.transition_ticket(tid, 'Rechecking', actor='system', note='Running deterministic recheck 2')
        t = self.store.transition_ticket(
            tid,
            'Resolved',
            actor='author',
            note='Verified 0.89 matches Figure 1 and raw table',
            recheck_receipt={'passed': True, 'evidence_verified': True, 'verifier': 'deterministic_numeric_gate'},
            author_confirmed=True,
        )
        visited.add(t['status'])

        self.assertEqual(visited, set(TICKET_STATES_V2))
        self.assertEqual(t['status'], 'Resolved')
        chain = self.store.verify_ticket_audit_chain('proj_alpha')
        self.assertTrue(chain['valid'])
        self.assertEqual(chain['checked'], 15)  # 1 create + 14 transitions

    def test_illegal_transitions_raise_invalid_transition_error(self) -> None:
        t = self.store.create_ticket(
            project_id='proj_illegal',
            title='Sample size inconsistency',
            risk_level='high',
            status='Detected',
        )
        tid = t['ticket_id']

        # Detected -> Resolved directly MUST raise InvalidTransitionError (ValueError)
        with self.assertRaises(InvalidTransitionError) as ctx1:
            self.store.transition_ticket(
                tid,
                'Resolved',
                actor='author',
                recheck_receipt={'passed': True, 'evidence_verified': True},
                author_confirmed=True,
            )
        self.assertIsInstance(ctx1.exception, ValueError)

        # Detected -> Awaiting Author directly MUST raise InvalidTransitionError
        with self.assertRaises(InvalidTransitionError):
            self.store.transition_ticket(tid, 'Awaiting Author', actor='author')

        # Move legally to Awaiting Author
        self.store.transition_ticket(tid, 'Under Review', actor='reviewer')
        self.store.transition_ticket(tid, 'Awaiting Author', actor='reviewer')

        # Awaiting Author -> Resolved directly without Revision Submitted -> Rechecking MUST fail
        with self.assertRaises(InvalidTransitionError):
            self.store.transition_ticket(
                tid,
                'Resolved',
                actor='author',
                recheck_receipt={'passed': True, 'evidence_verified': True},
                author_confirmed=True,
            )

        # Revision Submitted -> Resolved directly without Rechecking MUST fail
        self.store.transition_ticket(tid, 'Revision Submitted', actor='author')
        with self.assertRaises(InvalidTransitionError):
            self.store.transition_ticket(
                tid,
                'Resolved',
                actor='author',
                recheck_receipt={'passed': True, 'evidence_verified': True},
                author_confirmed=True,
            )

    def test_hard_gate_1_model_agent_system_never_closes_ticket(self) -> None:
        t = self.store.create_ticket(
            project_id='proj_gate1',
            title='Causal overclaiming',
            risk_level='high',
            status='Awaiting Author',
        )
        tid = t['ticket_id']

        # Non-closing actors attempting Deferred or Rejected with Evidence from Awaiting Author
        for bad_actor in sorted(NON_CLOSING_ACTORS):
            for closing_state in sorted(FINALIZING_STATES):
                with self.assertRaises(EpistemicPermissionError) as ctx:
                    self.store.transition_ticket(
                        tid,
                        closing_state,
                        actor=bad_actor,
                        rejection_evidence='some text',
                        recheck_receipt={'passed': True, 'evidence_verified': True},
                        author_confirmed=True,
                    )
                self.assertIsInstance(ctx.exception, PermissionError)
                self.assertEqual(ctx.exception.actor, bad_actor)

        # Even from Rechecking with a passing receipt, model/agent/system CANNOT enter Resolved!
        self.store.transition_ticket(tid, 'Revision Submitted', actor='author')
        self.store.transition_ticket(tid, 'Rechecking', actor='system')
        for bad_actor in ('model', 'agent', 'system'):
            with self.assertRaises(EpistemicPermissionError):
                self.store.transition_ticket(
                    tid,
                    'Resolved',
                    actor=bad_actor,
                    recheck_receipt={'passed': True, 'evidence_verified': True},
                    author_confirmed=True,
                )

        # Direct creation in a closing state by model/agent/system also blocked!
        for bad_actor in ('model', 'agent', 'system'):
            with self.assertRaises(EpistemicPermissionError):
                self.store.create_ticket(
                    project_id='proj_gate1',
                    title='Sneaky auto-closed ticket',
                    status='Resolved',
                    actor=bad_actor,
                )

        # Ticket must still be in Rechecking
        self.assertEqual(self.store.get_ticket(tid)['status'], 'Rechecking')

    def test_hard_gate_2_verbal_only_explanation_cannot_close_evidence_required_ticket(self) -> None:
        orig_text = 'Biomarker X achieved accuracy 0.95 (p = 0.012) and proves causal benefit.'
        t = self.store.create_ticket(
            project_id='proj_gate2',
            title='Prose vs Table numeric conflict',
            risk_level='critical',
            status='Awaiting Author',
            section='Results',
            paragraph_id='p4',
            verbatim_quote='accuracy 0.95',
            evidence_verification_required=True,
            requires_author_confirmation=True,
        )
        tid = t['ticket_id']

        # Case A: Verbal-only author response with unchanged text via submit_revision_and_recheck
        res_verbal = self.store.submit_revision_and_recheck(
            tid,
            revised_text=orig_text,
            original_text=orig_text,
            author_response='Trust me, 0.95 is fine in my opinion.',
            actor='author',
        )
        self.assertFalse(res_verbal['closed'])
        self.assertEqual(res_verbal['ticket']['status'], 'Unresolved')
        self.assertFalse(res_verbal['recheck_result']['evidence_verified'])

        # Case B: Direct transition Rechecking -> Resolved missing receipt / evidence_verified / author_confirmed
        self.store.transition_ticket(tid, 'Revision Submitted', actor='author', note='Edited draft')
        self.store.transition_ticket(tid, 'Rechecking', actor='system')

        # Missing recheck_receipt
        with self.assertRaises(EvidenceRequiredError):
            self.store.transition_ticket(tid, 'Resolved', actor='author', note='Explained verbally', author_confirmed=True)

        # passed=True but evidence_verified=False
        with self.assertRaises(EvidenceRequiredError):
            self.store.transition_ticket(
                tid,
                'Resolved',
                actor='author',
                recheck_receipt={'passed': True, 'evidence_verified': False},
                author_confirmed=True,
            )

        # passed=True, evidence_verified=True, but author_confirmed=False
        with self.assertRaises(EvidenceRequiredError):
            self.store.transition_ticket(
                tid,
                'Resolved',
                actor='author',
                recheck_receipt={'passed': True, 'evidence_verified': True},
                author_confirmed=False,
            )

        # Ticket still NOT resolved
        self.assertEqual(self.store.get_ticket(tid)['status'], 'Rechecking')

        # Case C: Real substantive revision + verified deterministic recheck + author confirmation closes ticket
        self.store.transition_ticket(tid, 'Awaiting Author', actor='author', note='Revising text cleanly')
        revised_text = 'Biomarker X achieved accuracy 0.89 (p = 0.021) and was associated with higher survival.'
        res_ok = self.store.submit_revision_and_recheck(
            tid,
            revised_text=revised_text,
            original_text=orig_text,
            author_response='Updated accuracy from 0.95 to 0.89 to match Table 1 and tempered causal phrasing.',
            actor='author',
            author_confirmed=True,
        )
        self.assertTrue(res_ok['closed'])
        self.assertEqual(res_ok['ticket']['status'], 'Resolved')
        self.assertTrue(res_ok['revision_diff']['has_text_change'])
        self.assertTrue(res_ok['recheck_result']['passed'])
        self.assertTrue(res_ok['recheck_result']['evidence_verified'])
        self.assertEqual(res_ok['transitions_applied'], ['Revision Submitted', 'Rechecking', 'Resolved'])

    def test_hard_gate_3_rejected_with_evidence_requires_author_and_evidence(self) -> None:
        t = self.store.create_ticket(
            project_id='proj_gate3',
            title='Potential duplicate cohort warning',
            risk_level='medium',
            status='Awaiting Author',
        )
        tid = t['ticket_id']

        # Empty / whitespace rejection evidence MUST raise EvidenceRequiredError
        with self.assertRaises(EvidenceRequiredError):
            self.store.transition_ticket(tid, 'Rejected with Evidence', actor='author', rejection_evidence='')
        with self.assertRaises(EvidenceRequiredError):
            self.store.transition_ticket(tid, 'Rejected with Evidence', actor='author', evidence='   ')
        with self.assertRaises(EvidenceRequiredError):
            self.store.transition_ticket(tid, 'Rejected with Evidence', actor='author', evidence=[])

        # Reviewer (non-author) cannot reject with evidence
        with self.assertRaises(EpistemicPermissionError):
            self.store.transition_ticket(
                tid,
                'Rejected with Evidence',
                actor='reviewer',
                rejection_evidence='Different hospital IDs in Supplementary Table S2',
            )

        # Author + substantive rejection_evidence succeeds
        updated = self.store.transition_ticket(
            tid,
            'Rejected with Evidence',
            actor='author',
            note='Cohorts come from independent registries',
            rejection_evidence={'source': 'Supplementary Table S2', 'proof': 'Hospital A (2021) vs Hospital B (2024), zero patient overlap'},
        )
        self.assertEqual(updated['status'], 'Rejected with Evidence')
        self.assertEqual(len(updated['counter_evidence']), 1)

    def test_safe_reversible_undo_and_finalized_resolved_refusal(self) -> None:
        t = self.store.create_ticket(
            project_id='proj_undo',
            title='Missing power analysis',
            risk_level='medium',
            status='Detected',
        )
        tid = t['ticket_id']
        self.store.transition_ticket(tid, 'Evidence Pending', actor='system')
        self.store.transition_ticket(tid, 'Under Review', actor='reviewer')
        self.store.transition_ticket(tid, 'Awaiting Author', actor='reviewer')
        self.store.transition_ticket(tid, 'Deferred', actor='author', note='Temporarily defer')

        audit_before_undo = self.store.list_audit_log('proj_undo', ticket_id=tid)
        self.assertEqual(len(audit_before_undo), 5)

        # Safe undo: Deferred -> Awaiting Author appends compensating audit row (never deletes!)
        reverted = self.store.undo_last_transition(tid, actor='author')
        self.assertEqual(reverted['status'], 'Awaiting Author')
        audit_after_undo = self.store.list_audit_log('proj_undo', ticket_id=tid)
        self.assertEqual(len(audit_after_undo), 6)
        self.assertEqual(audit_after_undo[-1]['action'], 'undo_transition')
        self.assertEqual(audit_after_undo[-1]['from_status'], 'Deferred')
        self.assertEqual(audit_after_undo[-1]['to_status'], 'Awaiting Author')

        # Model/agent/system cannot undo
        self.store.transition_ticket(tid, 'Under Review', actor='author')
        with self.assertRaises(EpistemicPermissionError):
            self.store.undo_last_transition(tid, actor='agent')

        # Now finalize ticket to Resolved
        self.store.transition_ticket(tid, 'Awaiting Author', actor='reviewer')
        self.store.transition_ticket(tid, 'Revision Submitted', actor='author')
        self.store.transition_ticket(tid, 'Rechecking', actor='system')
        self.store.transition_ticket(
            tid,
            'Resolved',
            actor='author',
            recheck_receipt={'passed': True, 'evidence_verified': True},
            author_confirmed=True,
        )

        # Unsafe undo on finalized Resolved ticket MUST raise UnsafeUndoError!
        with self.assertRaises(UnsafeUndoError):
            self.store.undo_last_transition(tid, actor='author')

        # Standard explicit reopen Resolved -> Rechecking works cleanly
        reopened = self.store.transition_ticket(tid, 'Rechecking', actor='author', note='Reopen after new data check')
        self.assertEqual(reopened['status'], 'Rechecking')

        # Hash chain remains 100% valid
        self.assertTrue(self.store.verify_ticket_audit_chain('proj_undo')['valid'])

    def test_auto_creation_dedup_filtering_sorting_clustering_and_dependencies(self) -> None:
        quality_result = {
            'findings': [
                {
                    'rule_id': 'STAT:CI_MISMATCH',
                    'title': 'Results 95% CI inconsistent with reported p-value',
                    'severity': 'critical',
                    'section': 'Results',
                    'paragraph_id': 'p4',
                    'quote': 'accuracy 0.95 (95% CI: 0.88-0.99, p = 0.012)',
                    'suggestion': 'Recompute 95% CI from raw test counts.',
                },
                {
                    'rule_id': 'STAT:SAMPLE_SPLIT',
                    'title': 'Results sample split denominator mismatch in n=120 cohort',
                    'severity': 'high',
                    'section': 'Results',
                    'paragraph_id': 'p4',
                    'quote': 'n = 120 patients',
                    'suggestion': 'Verify train/test patient counts sum to 120.',
                },
                {
                    'rule_id': 'CAUSAL:OBSERVATIONAL_CLAIM',
                    'title': 'Discussion makes causal survival claim from observational accuracy 0.95 study',
                    'severity': 'high',
                    'section': 'Discussion',
                    'paragraph_id': 'p5',
                    'quote': 'proves that Biomarker X causally reduces mortality',
                    'suggestion': 'Replace causal verbs with associational phrasing.',
                },
            ]
        }
        expert_result = {
            'expert_opinions': [
                {
                    'expert_role': 'statistical_methodologist',
                    'stance': 'confirm',
                    'paragraph_id': 'p4',
                    'rule_id': 'STAT:CI_MISMATCH',
                    'summary': 'Confirmed CI width mismatch.',
                }
            ],
            'counter_reviews': [
                {
                    'expert_role': 'independent_counter_reviewer',
                    'stance': 'counter',
                    'paragraph_id': 'p4',
                    'rule_id': 'STAT:CI_MISMATCH',
                    'summary': 'Could be Clopper-Pearson exact CI rather than Wald CI; check method.',
                    'has_dispute': True,
                }
            ],
        }

        batch1 = self.store.create_tickets_from_quality_and_experts(
            'proj_hub', 'ms_v1', quality_result, expert_result=expert_result
        )
        self.assertEqual(batch1['created_count'], 3)
        self.assertEqual(batch1['deduplicated_count'], 0)

        # Running a second time deduplicates cleanly!
        batch2 = self.store.create_tickets_from_quality_and_experts(
            'proj_hub', 'ms_v1', quality_result, expert_result=expert_result
        )
        self.assertEqual(batch2['created_count'], 0)
        self.assertEqual(batch2['deduplicated_count'], 3)

        # Verify automatic dependency wiring: Discussion causal ticket depends on upstream Results stat tickets
        all_t = self.store.list_tickets('proj_hub', sort_by='risk')
        self.assertEqual(len(all_t), 3)
        disc_ticket = next(t for t in all_t if t['section'] == 'Discussion')
        self.assertTrue(len(disc_ticket['dependencies']) >= 1)

        # Filtering: has_expert_dispute, awaiting_author_only, section, risk_level, sort_by
        disputed = self.store.list_tickets('proj_hub', has_expert_dispute=True)
        self.assertEqual(len(disputed), 1)
        self.assertIn('STAT:CI_MISMATCH', disputed[0]['triggered_rules'])

        awaiting = self.store.list_tickets('proj_hub', awaiting_author_only=True)
        self.assertEqual(len(awaiting), 3)

        by_sec = self.store.list_tickets('proj_hub', sort_by='section')
        self.assertEqual(by_sec[0]['section'], 'Results')
        self.assertEqual(by_sec[-1]['section'], 'Discussion')

        # Clustering & Graph structure
        graph = self.store.aggregate_and_cluster_tickets('proj_hub')
        self.assertEqual(graph['total_tickets'], 3)
        self.assertTrue(graph['cluster_count'] <= 2)  # Two STAT tickets in Results cluster together
        self.assertEqual(len(graph['nodes']), 3)
        edge_types = {e['type'] for e in graph['edges']}
        self.assertIn('depends_on', edge_types)
        self.assertIn('same_paragraph', edge_types)
        self.assertIn('Results', graph['by_section'])
        self.assertIn('Awaiting Author', graph['by_status'])

        # Project isolation check: proj_other sees zero tickets from proj_hub
        self.assertEqual(self.store.list_tickets('proj_other'), [])

    def test_audit_log_immutability_triggers_and_tamper_detection(self) -> None:
        t = self.store.create_ticket(project_id='proj_audit', title='Audit test', risk_level='low')
        self.store.transition_ticket(t['ticket_id'], 'Under Review', actor='reviewer')

        # SQLite BEFORE UPDATE / BEFORE DELETE triggers MUST abort any mutation
        conn = sqlite3.connect(self.db_path)
        try:
            with self.assertRaises(sqlite3.DatabaseError):
                conn.execute("UPDATE ticket_audit_log SET note = 'tampered' WHERE seq = 1")
            with self.assertRaises(sqlite3.DatabaseError):
                conn.execute('DELETE FROM ticket_audit_log WHERE seq = 1')
        finally:
            conn.close()

        # Verify chain is valid
        ok = self.store.verify_ticket_audit_chain('proj_audit')
        self.assertTrue(ok['valid'])
        self.assertEqual(ok['checked'], 2)

        # Simulate hostile offline DB tamper (dropping triggers directly on sqlite file) -> verify_ticket_audit_chain catches it!
        conn = sqlite3.connect(self.db_path)
        try:
            conn.execute('DROP TRIGGER trg_ticket_audit_log_no_update')
            conn.execute("UPDATE ticket_audit_log SET note = 'forged_note' WHERE seq = 1")
            conn.commit()
        finally:
            conn.close()

        tampered = self.store.verify_ticket_audit_chain('proj_audit')
        self.assertFalse(tampered['valid'])
        self.assertEqual(len(tampered['broken_entries']), 1)
        self.assertEqual(tampered['broken_entries'][0]['seq'], 1)

    def test_module_level_helpers_and_multi_project_audit_chain_verification(self) -> None:
        tx = create_ticket(project_id='proj_x', title='X stat check', risk_level='high', status='Awaiting Author', db_path=self.db_path)
        ty = create_ticket(project_id='proj_y', title='Y design check', risk_level='medium', status='Awaiting Author', db_path=self.db_path)

        transition_ticket(tx['ticket_id'], 'Deferred', actor='author', note='Wait X', db_path=self.db_path)
        transition_ticket(ty['ticket_id'], 'Deferred', actor='author', note='Wait Y', db_path=self.db_path)
        undo_last_transition(tx['ticket_id'], actor='author', db_path=self.db_path)

        self.assertEqual(len(list_tickets('proj_x', db_path=self.db_path)), 1)
        self.assertEqual(len(list_tickets('proj_y', db_path=self.db_path)), 1)
        self.assertEqual(list_tickets('proj_x', db_path=self.db_path)[0]['status'], 'Awaiting Author')
        self.assertEqual(list_tickets('proj_y', db_path=self.db_path)[0]['status'], 'Deferred')

        clust = aggregate_and_cluster_tickets('proj_x', db_path=self.db_path)
        self.assertEqual(clust['total_tickets'], 1)

        # Interleaved projects each have valid independent SHA-256 chains AND global verification passes
        cx = verify_ticket_audit_chain('proj_x', db_path=self.db_path)
        cy = verify_ticket_audit_chain('proj_y', db_path=self.db_path)
        call = verify_ticket_audit_chain(None, db_path=self.db_path)
        self.assertTrue(cx['valid'])
        self.assertEqual(cx['checked'], 3)
        self.assertTrue(cy['valid'])
        self.assertEqual(cy['checked'], 2)
        self.assertTrue(call['valid'])
        self.assertEqual(call['checked'], 5)
        self.assertEqual(set(call['projects_checked']), {'proj_x', 'proj_y'})

    def test_submit_revision_custom_recheck_fn_and_unconfirmed_pause(self) -> None:
        orig = 'We report accuracy 0.95 on the validation cohort.'
        t = create_ticket(
            project_id='proj_recheck',
            title='Accuracy value conflict',
            risk_level='critical',
            status='Awaiting Author',
            verbatim_quote='accuracy 0.95',
            evidence_verification_required=True,
            requires_author_confirmation=True,
            db_path=self.db_path,
        )
        tid = t['ticket_id']

        # 1. Text edited elsewhere, but flagged verbatim quote left untouched -> Unresolved
        res_untouched = submit_revision_and_recheck(
            tid,
            revised_text='We report accuracy 0.95 on the expanded validation cohort.',
            original_text=orig,
            author_response='Added the word expanded.',
            db_path=self.db_path,
        )
        self.assertFalse(res_untouched['closed'])
        self.assertEqual(res_untouched['ticket']['status'], 'Unresolved')
        self.assertEqual(res_untouched['recheck_result']['reason'], 'flagged_verbatim_quote_unchanged')

        # 2. Custom recheck_fn returning evidence_verified=False -> Unresolved (NEVER closes)
        res_unverified = submit_revision_and_recheck(
            tid,
            revised_text='We report accuracy 0.89 on the validation cohort.',
            original_text=orig,
            author_response='Updated number',
            recheck_fn=lambda tkt, o, r, d: {'passed': True, 'evidence_verified': False, 'reason': 'awaiting_table_hash'},
            db_path=self.db_path,
        )
        self.assertFalse(res_unverified['closed'])
        self.assertEqual(res_unverified['ticket']['status'], 'Unresolved')

        # 3. Custom recheck_fn passes + evidence_verified=True, but author_confirmed=False -> pauses at Rechecking
        res_pause = submit_revision_and_recheck(
            tid,
            revised_text='We report accuracy 0.89 on the validation cohort.',
            original_text=orig,
            author_response='Draft ready for final sign-off',
            recheck_fn=lambda tkt, o, r, d: {'passed': True, 'evidence_verified': True, 'verifier': 'numeric_table_gate'},
            author_confirmed=False,
            db_path=self.db_path,
        )
        self.assertFalse(res_pause['closed'])
        self.assertTrue(res_pause['awaiting_final_author_confirmation'])
        self.assertEqual(res_pause['ticket']['status'], 'Rechecking')

        # 4. Author gives explicit confirmation -> Resolved
        closed = transition_ticket(
            tid,
            'Resolved',
            actor='author',
            recheck_receipt=res_pause['recheck_result'],
            author_confirmed=True,
            note='Author final sign-off confirmed',
            db_path=self.db_path,
        )
        self.assertEqual(closed['status'], 'Resolved')


class TestSection10InnovationsV2(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / 'v8_workspace_v2.sqlite3'
        self.memory = ResearchDecisionMemoryStore(self.db_path)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_10_1_research_decision_memory_strict_project_isolation_and_privacy(self) -> None:
        fp_a = ResearchDecisionMemoryStore.compute_issue_fingerprint(
            section='Results',
            rule_ids=['STAT:CI_MISMATCH'],
            verbatim_quote='accuracy 0.95',
        )
        rec_a = self.memory.record_decision(
            'project_A',
            issue_fingerprint=fp_a,
            ticket_id='tkt_a1',
            rule_ids=['STAT:CI_MISMATCH'],
            author_action='adopted_revision',
            adopted_evidence=[{'source': 'recomputed_table_1', 'value': 0.89}],
            rule_effectiveness='validated_useful',
            overturned_prior_judgment=False,
            rationale='Confirmed prose typo; updated to 0.89.',
        )
        rec_b = self.memory.record_decision(
            'project_B',
            issue_fingerprint=fp_a,  # Even identical fingerprint in Project B!
            ticket_id='tkt_b1',
            rule_ids=['STAT:CI_MISMATCH'],
            author_action='overturned_on_recheck',
            adopted_evidence=[{'source': 'secret_b_cohort'}],
            rule_effectiveness='false_positive',
            overturned_prior_judgment=True,
            rationale='Confidential Project B exact CI method.',
        )

        self.assertEqual(rec_a['schema'], SCHEMA_INNOVATIONS_V2)
        self.assertFalse(rec_a['external_training_allowed'])
        self.assertFalse(rec_a['cross_project_sharing_allowed'])
        self.assertFalse(rec_b['external_training_allowed'])
        self.assertFalse(rec_b['cross_project_sharing_allowed'])

        # Project A query returns ONLY Project A records — ZERO leakage from Project B!
        qa = self.memory.query_project_memory('project_A', issue_fingerprint=fp_a)
        self.assertEqual(len(qa), 1)
        self.assertEqual(qa[0]['project_id'], 'project_A')
        self.assertEqual(qa[0]['ticket_id'], 'tkt_a1')
        self.assertNotIn('secret_b_cohort', str(qa))

        # Project B query returns ONLY Project B records
        qb = self.memory.query_project_memory('project_B', overturned_only=True)
        self.assertEqual(len(qb), 1)
        self.assertEqual(qb[0]['project_id'], 'project_B')
        self.assertTrue(qb[0]['overturned_prior_judgment'])

        # Project C returns empty list
        self.assertEqual(self.memory.query_project_memory('project_C'), [])

        # Empty project_id MUST raise ValueError
        with self.assertRaises(ValueError):
            self.memory.query_project_memory('')
        with self.assertRaises(ValueError):
            self.memory.record_decision('   ', issue_fingerprint='fp', author_action='deferred')

        # Attempting to enable external training or cross-project sharing MUST raise PermissionError
        with self.assertRaises(PermissionError):
            self.memory.record_decision(
                'project_A',
                issue_fingerprint='fp2',
                author_action='deferred',
                external_training_allowed=True,
            )
        with self.assertRaises(PermissionError):
            self.memory.record_decision(
                'project_A',
                issue_fingerprint='fp3',
                author_action='deferred',
                cross_project_sharing_allowed=True,
            )

        # Verify summary is strictly project-scoped
        sum_a = self.memory.summarize_project_memory('project_A')
        self.assertEqual(sum_a['total_records'], 1)
        self.assertEqual(sum_a['overturned_prior_judgment_count'], 0)
        self.assertFalse(sum_a['external_training_allowed'])
        self.assertFalse(sum_a['cross_project_sharing_allowed'])

        # Enum validation
        self.assertEqual(len(VALID_AUTHOR_ACTIONS_V2), 4)
        self.assertEqual(len(VALID_RULE_EFFECTIVENESS_V2), 3)

    def test_10_2_scientific_revision_impact_graph_and_minimal_recheck(self) -> None:
        orig_doc = _sample_manuscript_v1()
        rev_doc = _sample_manuscript_v2_targeted_edit()

        tickets = [
            {
                'ticket_id': 'tkt_res_num',
                'title': 'Accuracy 0.95 mismatch in Figure 1',
                'status': 'Awaiting Author',
                'risk_level': 'critical',
                'section': 'Results',
                'paragraph_id': 'p4',
                'verbatim_quote': 'accuracy 0.95',
                'triggered_rules': ['STAT:NUMERIC_CONFLICT'],
                'dependencies': [],
            },
            {
                'ticket_id': 'tkt_disc_causal',
                'title': 'Overstated causal claim in Discussion',
                'status': 'Awaiting Author',
                'risk_level': 'high',
                'section': 'Discussion',
                'paragraph_id': 'p5',
                'verbatim_quote': 'proves that Biomarker X causally reduces mortality',
                'triggered_rules': ['CAUSAL:OBSERVATIONAL_CLAIM'],
                'dependencies': ['tkt_res_num'],
            },
            {
                'ticket_id': 'tkt_abs_downstream',
                'title': 'Abstract accuracy alignment',
                'status': 'Awaiting Author',
                'risk_level': 'high',
                'section': 'Abstract',
                'paragraph_id': 'p1',
                'verbatim_quote': 'accuracy 0.95',
                'triggered_rules': ['CONSISTENCY:ABSTRACT_RESULTS'],
                'dependencies': ['tkt_res_num'],
            },
            {
                'ticket_id': 'tkt_intro_unrelated',
                'title': 'Introduction citation formatting',
                'status': 'Awaiting Author',
                'risk_level': 'low',
                'section': 'Introduction',
                'paragraph_id': 'p2',
                'verbatim_quote': 'Prior studies [1, 2]',
                'triggered_rules': ['STYLE:INTRO_CITE'],
                'dependencies': [],
            },
        ]
        expert_result = {
            'expert_opinions': [
                {
                    'id': 'exp_stat_1',
                    'expert_role': 'statistical_methodologist',
                    'paragraph_id': 'p4',
                    'section': 'Results',
                    'ticket_id': 'tkt_res_num',
                    'summary': 'Accuracy 0.95 needs reconciliation with Figure 1.',
                },
                {
                    'id': 'exp_intro_1',
                    'expert_role': 'literature_reviewer',
                    'paragraph_id': 'p2',
                    'section': 'Introduction',
                    'summary': 'Introduction background looks complete.',
                },
            ]
        }
        figures_report = {
            'figures': [
                {
                    'figure_id': 'Figure 1',
                    'chart_type': 'bar_chart',
                    'paragraph_ids': ['p4'],
                    'caption': 'Accuracy comparison across Biomarker X (0.89) and baseline.',
                }
            ]
        }
        evidence_network = {
            'nodes': [
                {'id': 'ev_cohort_1', 'type': 'Evidence', 'paragraph_id': 'p4', 'label': 'Accuracy 0.95 on test cohort'},
                {'id': 'claim_p5', 'type': 'Claim', 'paragraph_id': 'p5', 'label': 'Biomarker X causally reduces mortality'},
            ]
        }

        impact = compute_scientific_revision_impact(
            orig_doc,
            rev_doc,
            tickets=tickets,
            expert_result=expert_result,
            figures_report=figures_report,
            evidence_network=evidence_network,
        )

        self.assertEqual(impact['schema'], SCHEMA_INNOVATIONS_V2)
        self.assertEqual([c['paragraph_id'] for c in impact['changed_paragraphs']], ['p4', 'p5'])
        self.assertEqual(len(impact['added_paragraphs']), 0)
        self.assertEqual(len(impact['removed_paragraphs']), 0)
        self.assertEqual(len(impact['unchanged_paragraphs']), 4)

        # All 7 required blast-radius targets populated accurately
        claim_pids = {c['paragraph_id'] for c in impact['affected_claims']}
        self.assertIn('p4', claim_pids)
        self.assertIn('p5', claim_pids)
        self.assertIn('p1', claim_pids)  # Downstream Abstract claim referencing changed number 0.95!

        self.assertTrue(len(impact['affected_evidence']) >= 1)
        self.assertTrue(any(f['figure_id'] == 'Figure 1' for f in impact['affected_figures']))
        self.assertTrue(any(c['citation_ref'] == '[4]' and c['impact_type'] == 'citation_added' for c in impact['affected_citations']))

        aff_ticket_ids = {t['ticket_id'] for t in impact['affected_tickets']}
        self.assertIn('tkt_res_num', aff_ticket_ids)
        self.assertIn('tkt_disc_causal', aff_ticket_ids)
        self.assertIn('tkt_abs_downstream', aff_ticket_ids)  # Propagated via dependency & metric overlap
        self.assertNotIn('tkt_intro_unrelated', aff_ticket_ids)  # Untouched Introduction ticket NOT re-triggered!

        aff_exp_ids = {e['conclusion_id'] for e in impact['affected_expert_conclusions']}
        self.assertIn('exp_stat_1', aff_exp_ids)
        self.assertNotIn('exp_intro_1', aff_exp_ids)

        # Minimal targeted recheck plan explicitly skips untouched sections!
        plan = impact['minimal_recheck_plan']
        self.assertTrue(plan['full_rerun_avoided'])
        self.assertEqual(plan['targeted_paragraph_ids'], ['p4', 'p5'])
        self.assertIn('Introduction', plan['skipped_unchanged_sections'])
        self.assertIn('Limitations', plan['skipped_unchanged_sections'])
        self.assertIn('STAT:NUMERIC_CONFLICT', plan['rules_to_rerun'])
        self.assertNotIn('STYLE:INTRO_CITE', plan['rules_to_rerun'])
        self.assertIn('statistical_methodologist', plan['experts_to_rerun'])
        self.assertIn('figure_data_verifier', plan['experts_to_rerun'])

        # Renderable graph structure
        self.assertTrue(len(impact['nodes']) >= 6)
        self.assertTrue(len(impact['edges']) >= 5)
        self.assertEqual(impact['graph']['nodes'], impact['nodes'])
        self.assertEqual(impact['graph']['edges'], impact['edges'])

    def test_10_3_submission_readiness_v2_honesty_invariant_and_buckets(self) -> None:
        doc = _sample_manuscript_v1()
        quality_report = {
            'dimensions': {
                'statistical_rigor': {'status': 'blocking', 'summary': 'Accuracy/CI conflict in Results'},
                'reproducibility': {'status': 'needs_verification', 'summary': 'Raw data missing'},
                'structure_coherence': {'status': 'pass', 'findings': []},
            }
        }
        tickets = [
            {'ticket_id': 't1', 'title': 'CI mismatch', 'status': 'Awaiting Author', 'risk_level': 'critical', 'uncertainty': 'Need raw counts'},
            {'ticket_id': 't2', 'title': 'Minor wording', 'status': 'Deferred', 'risk_level': 'low'},
            {'ticket_id': 't3', 'title': 'Fixed typo', 'status': 'Resolved', 'risk_level': 'medium'},
        ]
        ev_summary = {
            'missing_raw_data': True,
            'independence_unconfirmed_count': 2,
            'non_fulltext_citation_count': 1,
            'unresolved_true_conflicts': 1,
        }
        rev_progress = {
            'pending_revisions': 1,
            'verbal_only_responses': 1,
            'rechecked_passed': 1,
        }

        readiness = evaluate_submission_readiness_v2(
            document=doc,
            quality_report=quality_report,
            tickets=tickets,
            evidence_sufficiency_summary=ev_summary,
            revision_progress=rev_progress,
            discipline='clinical',
            venue_template_id='nature_portfolio_ref_v1',
        )

        self.assertEqual(readiness['schema'], SCHEMA_INNOVATIONS_V2)
        # HARD EPISTEMIC INVARIANT
        self.assertIs(readiness['predicts_acceptance'], False)
        self.assertIsNone(readiness['acceptance_probability'])
        self.assertIs(readiness['guarantees_publication'], False)
        self.assertIn('不预测', readiness['honesty_notice'])
        self.assertIn('不代表保证录用', readiness['honesty_notice'])

        # Reused real Nature reference template cleanly
        self.assertEqual(readiness['venue_template']['template_id'], 'nature_portfolio_ref_v1')
        self.assertFalse(readiness['venue_template']['is_official_requirement'])

        # All 4 checklist buckets populated properly
        self.assertEqual(readiness['readiness_stage'], 'blocked_by_open_issues')
        self.assertTrue(len(readiness['blockers']) >= 3)
        self.assertTrue(len(readiness['recommended_before_submit']) >= 1)
        self.assertTrue(len(readiness['verified_ready']) >= 2)
        self.assertTrue(len(readiness['unknowns_requiring_author_check']) >= 3)

    def test_10_4_explainable_research_decisions_7_field_completeness(self) -> None:
        doc = _sample_manuscript_v1()
        ticket_item = {
            'ticket_id': 'tkt_exp_01',
            'title': 'Observational study uses strong causal claim',
            'risk_level': 'high',
            'section': 'Discussion',
            'paragraph_id': 'p5',
            'verbatim_quote': 'proves that Biomarker X causally reduces mortality',
            'triggered_rules': [
                {
                    'rule_id': 'CLIN:CAUSAL_OVERCLAIM',
                    'version': 'v8.2',
                    'discipline': 'clinical',
                    'source_basis': 'STROBE Statement Item 20 & LunHeng Epistemic Standard',
                }
            ],
            'supporting_evidence': [
                {'paragraph_id': 'p3', 'section': 'Methods', 'quote': 'retrospective observational study with n = 120 patients'}
            ],
            'counter_evidence': [
                {'source': 'independent_counter_reviewer', 'summary': 'Check if propensity score matching or IV analysis is in Appendix.'}
            ],
            'uncertainty': 'Supplementary appendix was not attached; causal sensitivity analysis unknown.',
            'revision_suggestion': 'Replace "proves ... causally reduces" with "is associated with lower observed mortality".',
        }

        card = build_explainable_decision_card(ticket_item, document=doc)
        self.assertEqual(card['schema'], SCHEMA_INNOVATIONS_V2)
        self.assertEqual(card['source_kind'], 'ticket')

        # Verify ALL 7 required fields exist and are rich & well-structured
        required_7 = (
            'why_triggered',
            'supporting_evidence',
            'rules_applied',
            'unknown_information',
            'counter_evidence',
            'revision_rationale',
            'author_confirmation_needed',
        )
        for field in required_7:
            self.assertIn(field, card)
            self.assertTrue(card[field], f'Field {field} must be non-empty')

        # Supporting evidence preserves verbatim quotes & locators
        quotes = [e['quote'] for e in card['supporting_evidence']]
        self.assertTrue(any('causally reduces mortality' in q for q in quotes))
        self.assertTrue(all('locator' in e for e in card['supporting_evidence']))

        # Rules applied has all 4 metadata keys: rule_id, version, discipline, source_basis
        r0 = card['rules_applied'][0]
        self.assertEqual(r0['rule_id'], 'CLIN:CAUSAL_OVERCLAIM')
        self.assertEqual(r0['version'], 'v8.2')
        self.assertEqual(r0['discipline'], 'clinical')
        self.assertIn('STROBE', r0['source_basis'])

        # Unknowns, counter-evidence, revision rationale, author confirmation
        self.assertTrue(any('appendix' in u.lower() for u in card['unknown_information']))
        self.assertTrue(any('propensity' in c['summary'].lower() for c in card['counter_evidence']))
        self.assertFalse(card['revision_rationale']['auto_rewrite_applied'])
        self.assertTrue(card['author_confirmation_needed']['required'])
        self.assertTrue(card['author_confirmation_needed']['cannot_auto_close'])

        # Also works on an expert adjudication dict directly
        expert_adj = {
            'expert_role': 'biostatistician',
            'adjudication_basis': 'Non-majority evidence-weighted adjudication',
            'title': 'Unadjusted multiple comparisons across 14 endpoints',
            'section': 'Results',
            'paragraph_id': 'p4',
            'uncertainty': 'Primary vs secondary endpoint hierarchy not pre-specified.',
            'expert_opinions': [
                {'expert_role': 'counter_reviewer', 'stance': 'counter', 'summary': 'Exploratory analysis may be acceptable if labeled clearly.'}
            ],
        }
        exp_card = build_explainable_decision_card(expert_adj, document=doc)
        self.assertEqual(exp_card['source_kind'], 'expert_adjudication')
        for field in required_7:
            self.assertIn(field, exp_card)
        self.assertTrue(len(exp_card['supporting_evidence']) >= 1)  # Looked up from doc p4!
        self.assertTrue(len(exp_card['counter_evidence']) >= 1)

    def test_10_1_sqlite_check_constraint_blocks_raw_privacy_override(self) -> None:
        conn = sqlite3.connect(self.db_path)
        try:
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    """
                    INSERT INTO research_decision_memory_v2 (
                        memory_id, project_id, issue_fingerprint, ticket_id, rule_ids_json,
                        author_action, adopted_evidence_json, rule_effectiveness,
                        overturned_prior_judgment, rationale,
                        external_training_allowed, cross_project_sharing_allowed,
                        metadata_json, created_at
                    ) VALUES ('m1', 'p1', 'fp1', '', '[]', 'deferred', '[]', 'context_dependent', 0, '', 1, 0, '{}', '2026-12-17T00:00:00Z')
                    """
                )
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    """
                    INSERT INTO research_decision_memory_v2 (
                        memory_id, project_id, issue_fingerprint, ticket_id, rule_ids_json,
                        author_action, adopted_evidence_json, rule_effectiveness,
                        overturned_prior_judgment, rationale,
                        external_training_allowed, cross_project_sharing_allowed,
                        metadata_json, created_at
                    ) VALUES ('m2', 'p1', 'fp2', '', '[]', 'deferred', '[]', 'context_dependent', 0, '', 0, 1, '{}', '2026-12-17T00:00:00Z')
                    """
                )
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    """
                    INSERT INTO research_decision_memory_v2 (
                        memory_id, project_id, issue_fingerprint, ticket_id, rule_ids_json,
                        author_action, adopted_evidence_json, rule_effectiveness,
                        overturned_prior_judgment, rationale,
                        external_training_allowed, cross_project_sharing_allowed,
                        metadata_json, created_at
                    ) VALUES ('m3', '   ', 'fp3', '', '[]', 'deferred', '[]', 'context_dependent', 0, '', 0, 0, '{}', '2026-12-17T00:00:00Z')
                    """
                )
        finally:
            conn.close()

    def test_10_2_impact_graph_added_removed_and_noop_revisions(self) -> None:
        doc = _sample_manuscript_v1()
        noop = compute_scientific_revision_impact(doc, doc)
        self.assertTrue(noop['minimal_recheck_plan']['no_op'])
        self.assertEqual(noop['diff_summary']['changed_count'], 0)
        self.assertEqual(noop['minimal_recheck_plan']['rules_to_rerun'], [])

        rev = _sample_manuscript_v1()
        # Remove p2 (Introduction with [1, 2]) and add p7 (Supplementary Figure 2 + arXiv ref)
        rev['manuscript']['paragraphs'].pop(1)
        rev['manuscript']['paragraphs'].append({
            'id': 'p7',
            'section': 'Supplementary',
            'text': 'Supplementary Figure 2 demonstrates calibration curves referencing arXiv:2501.01234v1.',
        })
        impact = compute_scientific_revision_impact(doc, rev)
        self.assertEqual([p['paragraph_id'] for p in impact['removed_paragraphs']], ['p2'])
        self.assertEqual([p['paragraph_id'] for p in impact['added_paragraphs']], ['p7'])
        self.assertTrue(any(f['figure_id'] == 'Figure 2' for f in impact['affected_figures']))
        self.assertTrue(any('arXiv:2501.01234v1' in c['citation_ref'] for c in impact['affected_citations']))
        self.assertTrue(any(c['impact_type'] == 'citation_removed' for c in impact['affected_citations']))

    def test_end_to_end_ticket_revision_memory_readiness_explainability_loop(self) -> None:
        store = TicketWorkflowStoreV2(self.db_path)
        orig_doc = _sample_manuscript_v1()
        rev_doc = _sample_manuscript_v2_targeted_edit()

        # 1. Auto-create ticket from quality finding
        batch = store.create_tickets_from_quality_and_experts(
            'proj_e2e',
            'ms_e2e',
            {
                'findings': [
                    {
                        'rule_id': 'CLIN:CAUSAL_OVERCLAIM',
                        'title': 'Observational study uses causal verb proves',
                        'severity': 'critical',
                        'section': 'Discussion',
                        'paragraph_id': 'p5',
                        'quote': 'proves that Biomarker X causally reduces mortality',
                        'suggestion': 'Soften causal verb to observational association.',
                    }
                ]
            },
        )
        tkt = batch['tickets'][0]

        # 2. Build 7-field Explainable Decision Card
        card = build_explainable_decision_card(tkt, document=orig_doc)
        self.assertEqual(card['why_triggered']['paragraph_id'], 'p5')
        self.assertTrue(card['author_confirmation_needed']['cannot_auto_close'])

        # 3. Compute Scientific Revision Impact Graph
        impact = compute_scientific_revision_impact(orig_doc, rev_doc, tickets=[tkt])
        self.assertEqual([t['ticket_id'] for t in impact['affected_tickets']], [tkt['ticket_id']])

        # 4. Submit author revision & verify deterministic recheck closes ticket
        rev_res = store.submit_revision_and_recheck(
            tkt['ticket_id'],
            revised_text=rev_doc['manuscript']['paragraphs'][4]['text'],
            original_text=orig_doc['manuscript']['paragraphs'][4]['text'],
            author_response='Replaced causal verb with observational association phrasing.',
            actor='author',
            author_confirmed=True,
        )
        self.assertTrue(rev_res['closed'])

        # 5. Record decision in project-isolated Research Decision Memory
        mem = self.memory.record_decision(
            'proj_e2e',
            issue_fingerprint=ResearchDecisionMemoryStore.compute_issue_fingerprint(
                section='Discussion',
                rule_ids=tkt['triggered_rules'],
                verbatim_quote=tkt['verbatim_quote'],
            ),
            ticket_id=tkt['ticket_id'],
            rule_ids=tkt['triggered_rules'],
            author_action='adopted_revision',
            adopted_evidence=[rev_res['recheck_result']],
            rule_effectiveness='validated_useful',
            overturned_prior_judgment=False,
            rationale='Tempered causal language after review.',
        )
        self.assertFalse(mem['external_training_allowed'])
        self.assertFalse(mem['cross_project_sharing_allowed'])

        # 6. Evaluate Submission Readiness V2 on closed ticket
        readiness = evaluate_submission_readiness_v2(
            document=rev_doc,
            tickets=store.list_tickets('proj_e2e'),
            revision_progress={'rechecked_passed': 1},
            discipline='clinical',
            venue_template_id='acl_arr_nlp_ref_v1',
        )
        self.assertIs(readiness['predicts_acceptance'], False)
        self.assertIsNone(readiness['acceptance_probability'])
        self.assertTrue(any(it['ticket_id'] == tkt['ticket_id'] for it in readiness['verified_ready']))
        self.assertTrue(store.verify_ticket_audit_chain('proj_e2e')['valid'])


if __name__ == '__main__':
    unittest.main()
