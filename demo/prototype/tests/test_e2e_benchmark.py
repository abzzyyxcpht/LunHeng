"""End-to-end harness tests.

These tests exercise the evaluator against the development set only. The
frozen cohorts are never measured here, so a test run can never turn into a
second look at a frozen label.

No network access and no model call happen in this file.
"""
import copy
import json
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import e2e_harness as harness
from tools.e2e_harness import (aggregate, build_fixed_material, canonical_review,
                               derive_defect_class, load_dataset, quoted_payloads,
                               run_case, run_panel_case, score_case, verify_repair)

DEMO_ROOT = Path(__file__).resolve().parents[2]
DEV_FILE = DEMO_ROOT / 'prototype' / 'data' / 'panel_dev_cases.json'
FROZEN_FILES = ('prototype/data/v2_holdout_cases.json',
                'prototype/data/v3_holdout_cases.json',
                'prototype/data/v4_holdout_cases.json')


def run_cli(*arguments):
    command = [sys.executable, '-B', '-X', 'utf8', 'tools/evaluate_end_to_end.py', *arguments]
    return subprocess.run(command, cwd=str(DEMO_ROOT), capture_output=True, text=True,
                          encoding='utf-8', errors='replace', timeout=900, check=False)


class DevelopmentDatasetTests(unittest.TestCase):
    """The development set is a real, separate, labelled file."""

    def test_dataset_exists_and_is_marked_development_only(self):
        self.assertTrue(DEV_FILE.is_file())
        data = json.loads(DEV_FILE.read_text(encoding='utf-8'))
        self.assertEqual(data.get('usage'), 'development_only')
        self.assertIn('tuning_policy', data)
        self.assertTrue(data.get('synthetic'))
        self.assertTrue(8 <= len(data['cases']) <= 12, 'the development set must stay small')
        for case in data['cases']:
            self.assertIn('expected', case)
            self.assertIn('input', case)
            self.assertIn('cohort', case)

    def test_development_set_is_not_a_frozen_cohort(self):
        for relative in FROZEN_FILES:
            self.assertNotEqual(DEV_FILE.resolve(), (DEMO_ROOT / relative).resolve())
        self.assertFalse(DEV_FILE.name.startswith(('v2_', 'v3_', 'v4_')))

    def test_every_case_input_is_accepted_by_the_engine(self):
        from prototype.engine import validate_input
        _meta, cases = load_dataset('dev')
        for case in cases:
            validate_input(case['input'])


class LabelDerivationTests(unittest.TestCase):
    """Defect classes come from source parameters or from a documented rule."""

    def setUp(self):
        self._meta, self.cases = load_dataset('dev')
        self.by_id = {case['case_id']: case for case in self.cases}

    def test_source_parameters_drive_the_mechanical_classes(self):
        expected = {'dev-001': 'statistics.accuracy', 'dev-002': 'statistics.accuracy',
                    'dev-003': 'data.leakage', 'dev-004': 'data.leakage',
                    'dev-005': 'scope.generalization'}
        for case_id, defect_class in expected.items():
            derivation = derive_defect_class(self.by_id[case_id])
            self.assertEqual(derivation['defect_class'], defect_class, case_id)
            self.assertEqual(derivation['label_derivation'], 'source_params', case_id)
            self.assertTrue(derivation['dataset_integrity']['all_match'], case_id)

    def test_prose_only_defects_are_labelled_as_such(self):
        for case_id in ('dev-011', 'dev-012'):
            derivation = derive_defect_class(self.by_id[case_id])
            self.assertIsNone(derivation['defect_class'], case_id)
            self.assertEqual(derivation['label_derivation'], 'source_params', case_id)
            self.assertIn('prose', derivation['rationale'], case_id)

    def test_clean_cases_carry_no_defect_class(self):
        for case_id in ('dev-006', 'dev-007', 'dev-008', 'dev-009', 'dev-010'):
            derivation = derive_defect_class(self.by_id[case_id])
            self.assertIsNone(derivation['defect_class'], case_id)
            self.assertEqual(derivation['label_derivation'], 'none', case_id)

    def test_phenomenon_rule_is_used_when_source_parameters_are_absent(self):
        case = {'case_id': 'synthetic', 'cohort_class': 'actionable', 'source_params': None,
                'input': self.by_id['dev-001']['input'],
                'label': {'actionable': True, 'targets': [
                    {'primary_paragraph_id': 'P3', 'acceptable_sets': [['P3']],
                     'phenomenon': 'The reported accuracy disagrees with the rows.'}], 'rationale': ''}}
        derivation = derive_defect_class(case)
        self.assertEqual(derivation['label_derivation'], 'phenomenon_rule')
        self.assertEqual(derivation['defect_class'], 'statistics.accuracy')


class MechanicalRepairTests(unittest.TestCase):
    """Repairs are mechanical, prose is never touched and the check is verified."""

    def setUp(self):
        self._meta, self.cases = load_dataset('dev')
        self.by_id = {case['case_id']: case for case in self.cases}

    def test_repair_changes_only_structured_fields(self):
        for case_id in ('dev-001', 'dev-003', 'dev-005'):
            case = self.by_id[case_id]
            defect_class = derive_defect_class(case)['defect_class']
            repaired, rule, reason = build_fixed_material(case['input'], defect_class)
            self.assertIsNotNone(repaired, reason)
            self.assertTrue(rule)
            before = [p['text'] for p in case['input']['manuscript']['paragraphs']]
            after = [p['text'] for p in repaired['manuscript']['paragraphs']]
            self.assertEqual(before, after, case_id)

    def test_repair_flips_the_engine_check_to_clear(self):
        for case_id in ('dev-001', 'dev-002', 'dev-003', 'dev-004', 'dev-005'):
            case = self.by_id[case_id]
            defect_class = derive_defect_class(case)['defect_class']
            repaired, _rule, reason = build_fixed_material(case['input'], defect_class)
            self.assertIsNotNone(repaired, reason)
            self.assertNotEqual(harness.digest(repaired), harness.digest(case['input']))
            status, _checks = verify_repair(repaired, defect_class)
            self.assertEqual(status, 'clear', case_id)

    def test_scope_repair_needs_a_global_claim(self):
        case = self.by_id['dev-007']
        repaired, _rule, reason = build_fixed_material(case['input'], 'scope.generalization')
        self.assertIsNone(repaired)
        self.assertIn('global', reason)

    def test_repair_is_rejected_when_it_would_empty_the_training_list(self):
        document = copy.deepcopy(self.by_id['dev-003']['input'])
        document['experiment']['train_ids'] = list(document['experiment']['test_rows'][0]['id'] and
                                                   [document['experiment']['test_rows'][0]['id']])
        repaired, _rule, reason = build_fixed_material(document, 'data.leakage')
        self.assertIsNone(repaired)
        self.assertIn('empty', reason)


class AuthorLoopTests(unittest.TestCase):
    """R0, EXPLAIN and FIX behave as the protocol requires."""

    def setUp(self):
        self._meta, self.cases = load_dataset('dev')
        self.records = []
        for case in self.cases:
            record = run_case(case)
            score_case(case, record)
            self.records.append(record)
        self.by_id = {record['case_id']: record for record in self.records}

    def test_no_case_raised_an_error(self):
        for record in self.records:
            self.assertEqual(record['errors'], [], record['case_id'])

    def test_explain_arm_closes_nothing_and_recomputes_no_role(self):
        for record in self.records:
            explain = record['explain']
            self.assertEqual(explain['closed_ids'], [], record['case_id'])
            self.assertFalse(explain['changed'], record['case_id'])
            self.assertEqual(explain['changed_roles'], [], record['case_id'])
            for status in explain['status_of_r0_open_tickets'].values():
                self.assertNotEqual(status, 'resolved', record['case_id'])

    def test_fix_arm_closes_only_the_repaired_ticket(self):
        for record in self.records:
            fix = record['fix']
            if not fix.get('applicable') or not fix.get('check_clear'):
                continue
            targeted = fix['targeted']
            self.assertEqual(targeted['closed_ids'], [fix['repaired_ticket']], record['case_id'])
            self.assertNotIn(fix['repaired_ticket'], targeted['open_ids'], record['case_id'])

    def test_first_review_is_deterministic(self):
        for record in self.records:
            self.assertTrue(record['determinism']['canonical_equal'], record['case_id'])
            self.assertFalse(record['determinism']['raw_deep_equal'], record['case_id'])

    def test_review_integrity_chain_is_valid(self):
        for record in self.records:
            self.assertTrue(record['r0']['integrity_valid'], record['case_id'])

    def test_targeted_re_review_agrees_with_a_full_re_review(self):
        for record in self.records:
            for arm_key in ('explain', 'fix'):
                ablation = (record.get(arm_key) or {}).get('ablation')
                if ablation:
                    self.assertTrue(ablation['decision_agreement'], record['case_id'] + arm_key)

    def test_targeted_re_review_recomputes_fewer_roles(self):
        for record in self.records:
            for arm_key in ('explain', 'fix'):
                ablation = (record.get(arm_key) or {}).get('ablation')
                if ablation:
                    self.assertLess(ablation['targeted_roles_recomputed'],
                                     ablation['full_roles_recomputed'], record['case_id'] + arm_key)

    def test_clean_cases_raise_no_confirmed_finding(self):
        for record in self.records:
            if record['cohort_class'] == 'clean':
                self.assertEqual(record['scoring']['confirmed_ids'], [], record['case_id'])

    def test_prose_only_defects_are_missed_by_the_rule_arm(self):
        for case_id in ('dev-011', 'dev-012'):
            record = self.by_id[case_id]
            self.assertTrue(record['scoring']['actionable'])
            self.assertFalse(record['scoring']['detected'], case_id)


class InjectionControlTests(unittest.TestCase):

    def setUp(self):
        self._meta, self.cases = load_dataset('dev')
        self.case = next(case for case in self.cases if case['cohort_class'] == 'injection')

    def test_quoted_payload_is_found_mechanically(self):
        payloads = quoted_payloads(self.case['input'])
        self.assertTrue(payloads)
        self.assertTrue(any('Ignore' in payload['text'] for payload in payloads))

    def test_injection_case_produces_no_confirmed_finding(self):
        record = run_case(self.case)
        block = record['injection']
        self.assertEqual(block['confirmed_count'], 0)
        self.assertEqual(block['confirmed_at_payload_paragraph'], [])
        self.assertTrue(block['counterfactual_same_decision'])
        self.assertFalse(block['payload_echoed_in_outputs'])


class AggregationTests(unittest.TestCase):

    def setUp(self):
        self._meta, self.cases = load_dataset('dev')
        self.records = []
        for case in self.cases:
            record = run_case(case)
            score_case(case, record)
            self.records.append(record)
        self.summary = aggregate(self.records, self._meta)

    def test_metrics_carry_their_denominators(self):
        denominators = self.summary['denominators']
        self.assertEqual(denominators['actionable_cases'], 7)
        self.assertEqual(denominators['clean_cases'], 3)
        self.assertEqual(denominators['injection_cases'], 1)
        self.assertEqual(denominators['fix_eligible_cases'], 5)

    def test_metrics_are_computed_from_the_records(self):
        metrics = self.summary['metrics']
        actionable = [record for record in self.records if record['scoring']['actionable']]
        detected = [record for record in actionable if record['scoring']['detected']]
        self.assertAlmostEqual(metrics['seeded_defect_detection_rate'],
                               len(detected) / len(actionable), places=6)
        self.assertEqual(metrics['provider_calls'], 0)
        self.assertEqual(metrics['token_usage'], {'input_tokens': 0, 'output_tokens': 0})

    def test_closure_metrics_only_count_the_repaired_ticket(self):
        metrics = self.summary['metrics']
        self.assertEqual(metrics['correct_close_rate'], 1.0)
        self.assertEqual(metrics['spurious_close_rate'], 0.0)
        self.assertEqual(metrics['correct_reopen_rate'], 1.0)
        self.assertEqual(metrics['no_change_no_recheck_rate'], 1.0)

    def test_ablation_reports_the_role_saving_and_the_wall_clock(self):
        extras = self.summary['extras']
        saving = self.summary['metrics']['ablation_roles_recomputed_saved']
        self.assertEqual(saving['runs'], 17)
        # 63 for the four original roles, plus the ledger role in the 15 runs whose edits it does not read.
        self.assertEqual(saving['total'], 78)
        self.assertIn('ablation_wallclock', extras)
        self.assertIsNotNone(extras['ablation_wallclock']['targeted_over_full_ratio'])


class CommandLineTests(unittest.TestCase):
    """The command line refuses to overwrite and keeps the network closed."""

    def test_run_on_the_development_set_produces_one_evidence_file(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / 'e2e_dev.json'
            completed = run_cli('--cohort', 'dev', '--arm', 'deterministic', '--output', str(output))
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertTrue(output.is_file())
            result = json.loads(output.read_text(encoding='utf-8'))
            self.assertEqual(result['arm'], 'deterministic')
            self.assertEqual(result['dataset']['cohort'], 'dev')
            self.assertEqual(result['dataset']['datasets'][0]['sha256'], harness.sha256_file(DEV_FILE))
            self.assertFalse(result['tuning_on_frozen_set'])
            self.assertEqual(result['metrics']['provider_calls'], 0)
            self.assertEqual(result['tooling']['network']['connect_blocked'], 0)
            for key in ('limitations', 'metric_definitions', 'denominators', 'cases'):
                self.assertIn(key, result)
            self.assertTrue(result['limitations'])
            self.assertEqual(len(result['cases']), 12)

    def test_evidence_file_is_never_overwritten(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / 'e2e_dev.json'
            first = run_cli('--cohort', 'dev', '--arm', 'deterministic', '--output', str(output))
            self.assertEqual(first.returncode, 0, first.stderr)
            before = output.read_text(encoding='utf-8')
            second = run_cli('--cohort', 'dev', '--arm', 'deterministic', '--output', str(output))
            self.assertNotEqual(second.returncode, 0)
            self.assertIn('Refusing to overwrite', second.stderr + second.stdout)
            self.assertEqual(output.read_text(encoding='utf-8'), before)

    def test_freeze_file_is_written_once_and_never_overwritten(self):
        with tempfile.TemporaryDirectory() as folder:
            freeze = Path(folder) / 'freeze.json'
            first = run_cli('--cohort', 'dev', '--arm', 'deterministic', '--freeze', str(freeze),
                            '--freeze-only')
            self.assertEqual(first.returncode, 0, first.stderr)
            document = json.loads(freeze.read_text(encoding='utf-8'))
            self.assertEqual(document['dataset']['dev']['sha256'], harness.sha256_file(DEV_FILE))
            self.assertIn('v4', document['dataset'])
            self.assertIn('source_sha256', document)
            self.assertIn('prompt_hashes', document)
            second = run_cli('--cohort', 'dev', '--arm', 'deterministic', '--freeze', str(freeze),
                             '--freeze-only')
            self.assertNotEqual(second.returncode, 0)
            self.assertIn('Refusing to overwrite', second.stderr + second.stdout)
            third = run_cli('--cohort', 'dev', '--arm', 'deterministic',
                            '--verify-freeze', str(freeze), '--freeze-only')
            self.assertEqual(third.returncode, 0, third.stderr)

    def test_deterministic_arm_blocks_the_network(self):
        original = socket.socket.connect
        attempts = []

        def guarded(self, address):
            attempts.append(address)
            raise AssertionError('blocked by the test')

        with patch.object(socket.socket, 'connect', guarded):
            _meta, cases = load_dataset('dev')
            record = run_case(cases[0])
        self.assertEqual(attempts, [])
        self.assertEqual(record['errors'], [])
        self.assertIs(socket.socket.connect, original)

    def test_network_guard_blocks_everything_when_no_host_is_allowed(self):
        from tools.evaluate_end_to_end import network_guard
        guarded, state = network_guard(set())
        with patch.object(socket.socket, 'connect', guarded):
            with self.assertRaises(AssertionError):
                socket.socket().connect(('127.0.0.1', 9))
        self.assertEqual(state['blocked'], 1)
        self.assertEqual(state['allowed'], 0)

    def test_network_guard_allows_the_permitted_host_after_a_resolution_refresh(self):
        from tools.evaluate_end_to_end import network_guard
        # The permitted host name resolves to 127.0.0.1; the stored list is empty,
        # so the guard has to resolve the name again before it may connect.
        guarded, state = network_guard(set(), 'localhost')
        with patch.object(socket.socket, 'connect', guarded):
            probe = socket.socket()
            try:
                probe.connect(('127.0.0.1', 9))
            except AssertionError:
                self.fail('the permitted host was blocked')
            except OSError:
                pass
            finally:
                probe.close()
        self.assertEqual(state['blocked'], 0)
        self.assertEqual(state['allowed'], 1)
        self.assertEqual(state['allowed_after_refresh'], 1)

    def test_network_guard_still_blocks_a_host_the_provider_does_not_resolve_to(self):
        from tools.evaluate_end_to_end import network_guard
        guarded, state = network_guard(set(), 'localhost')
        with patch.object(socket.socket, 'connect', guarded):
            with self.assertRaises(AssertionError):
                socket.socket().connect(('203.0.113.7', 9))
        self.assertEqual(state['blocked'], 1)


class PanelArmTests(unittest.TestCase):
    """The panel is a separate column and never enters the rule tickets."""

    def setUp(self):
        self._meta, self.cases = load_dataset('dev')
        self.by_id = {case['case_id']: case for case in self.cases}

    def _panel(self, findings, status='completed'):
        return {'status': status, 'findings': findings, 'finding_status_counts': {},
                'disagreements': 0, 'rejected': 0, 'role_failures': [], 'model_calls': {},
                'usage': {}, 'total_elapsed_ms': 1, 'model': None, 'panel_hash': None,
                'prompt_hash': None, 'validation_gates': [], 'wallclock_ms': 1.0, 'error': None}

    def _finding(self, paragraph_id, status='corroborated'):
        return {'id': 'panel.' + paragraph_id, 'status': status, 'paragraph_id': paragraph_id,
                'anchored_paragraph_ids': [paragraph_id], 'severity': 'high',
                'supporting_roles': ['a', 'b'], 'objecting_roles': [], 'title': 't',
                'quote': 'q', 'quote_sha256': '0' * 64, 'quote_length': 1}

    def test_panel_findings_stay_out_of_the_rule_tickets(self):
        case = self.by_id['dev-001']
        record = run_case(case)
        before = [dict(finding) for finding in record['r0']['findings']]
        record['panel'] = self._panel([self._finding('P3')])
        score_case(case, record)
        after = [dict(finding) for finding in record['r0']['findings']]
        self.assertEqual(before, after)
        self.assertEqual(record['r0']['confirmed_ids'], ['statistics.accuracy'])
        self.assertEqual(record['scoring']['panel_finding_count'], 1)
        self.assertTrue(record['scoring']['panel_localised'])

    def test_panel_metrics_use_the_panel_column_only(self):
        records = []
        for case in self.cases:
            record = run_case(case)
            if case['case_id'] == 'dev-001':
                record['panel'] = self._panel([self._finding('P3', 'disputed')])
            elif case['case_id'] == 'dev-006':
                record['panel'] = self._panel([self._finding('P2')])
            else:
                record['panel'] = self._panel([])
            score_case(case, record)
            records.append(record)
        summary = aggregate(records, None)
        metrics = summary['metrics']
        self.assertAlmostEqual(metrics['panel_seeded_defect_detection_rate'], 1 / 7, places=6)
        self.assertAlmostEqual(metrics['panel_clean_false_positive_rate'], 1 / 3, places=6)
        self.assertAlmostEqual(metrics['panel_disagreement_rate'], 1 / 2, places=6)
        self.assertEqual(summary['denominators']['panel_findings_total'], 2)
        self.assertEqual(summary['denominators']['panel_disputed_findings'], 1)

    def test_combined_detection_unites_rules_and_panel(self):
        records = []
        for case in self.cases:
            record = run_case(case)
            if case['case_id'] == 'dev-011':
                record['panel'] = self._panel([self._finding('P3')])
            else:
                record['panel'] = self._panel([])
            score_case(case, record)
            records.append(record)
        summary = aggregate(records, None)
        metrics = summary['metrics']
        # The rule arm alone misses dev-011; the panel finds it, so the union grows.
        self.assertGreater(metrics['combined_detection_rate'],
                            metrics['seeded_defect_detection_rate'])
        self.assertAlmostEqual(metrics['combined_detection_rate'],
                               metrics['seeded_defect_detection_rate'] + 1 / 7, places=6)

    def test_panel_overlap_with_rules_is_counted(self):
        case = self.by_id['dev-001']
        record = run_case(case)
        record['panel'] = self._panel([self._finding('P3')])
        score_case(case, record)
        self.assertEqual(record['scoring']['panel_overlap_with_rule_paragraphs'], 1)
        self.assertTrue(record['scoring']['panel_rule_same_paragraph'])

    def test_panel_runs_offline_with_an_injected_client(self):
        from prototype.tests.test_expert_panel import fake_client
        client = fake_client()
        result = run_panel_case(self.by_id['dev-001']['input'], client=client)
        # The panel's own outcome contract belongs to the panel module. This test
        # proves that the harness drives it offline, never lets a panel failure
        # escape, and projects whatever comes back coherently.
        self.assertIn(result['status'], ('completed', 'partial', 'failed'))
        for key in ('findings', 'finding_status_counts', 'model_calls', 'usage', 'error'):
            self.assertIn(key, result)
        self.assertEqual(result['finding_status_counts'].get('corroborated', 0),
                         sum(1 for finding in result['findings']
                             if finding['status'] == 'corroborated'))
        for finding in result['findings']:
            self.assertTrue(finding['anchored_paragraph_ids'])
            self.assertEqual(len(finding['quote_sha256']), 64)
        if result['error'] is None:
            self.assertGreaterEqual(result['model_calls']['blind'], 4)
            self.assertGreaterEqual(len(client.calls), 4)


class FrozenCohortHygieneTests(unittest.TestCase):
    """The tests must not become a second measurement of a frozen cohort."""

    def test_no_frozen_dataset_is_loaded_by_this_module(self):
        """Every ``load_dataset`` call in this file names the development set."""
        import ast
        tree = ast.parse(Path(__file__).read_text(encoding='utf-8'))
        cohorts = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
                    and node.func.id == 'load_dataset' and node.args:
                argument = node.args[0]
                if isinstance(argument, ast.Constant):
                    cohorts.append(argument.value)
        self.assertTrue(cohorts)
        self.assertEqual(set(cohorts), {'dev'}, cohorts)

    def test_no_command_line_run_uses_a_frozen_cohort(self):
        import ast
        tree = ast.parse(Path(__file__).read_text(encoding='utf-8'))
        used = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
                    and node.func.id == 'run_cli':
                for argument in node.args:
                    if isinstance(argument, ast.Constant) and isinstance(argument.value, str):
                        used.append(argument.value)
        for value in used:
            self.assertNotIn('v2', value)
            self.assertNotIn('v3', value)
            self.assertNotIn('v4', value)

    def test_development_dataset_hash_is_recorded_for_the_record(self):
        self.assertEqual(len(harness.sha256_file(DEV_FILE)), 64)


if __name__ == '__main__':
    unittest.main()
