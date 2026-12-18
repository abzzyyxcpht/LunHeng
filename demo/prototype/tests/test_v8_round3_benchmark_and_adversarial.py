# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Comprehensive unit & integration tests for LunHeng V8.0 Round 3 Direction A:
- Real Scientific Workflow Validation Set (14 cases, all 5 disciplines, all 14 stages)
- 12-Scenario Adversarial Suite (ADV-01..ADV-12)
- Dynamic Anti-Hardcoding & Content Mutation Verification
- All 11 Mandatory Evaluation Metrics & Honest Null Zero-Denominator Enforcement
- Live Active Error Analysis Engine & Receipts Verification
"""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
import re

import pytest

from prototype.v8_benchmark_v3 import (
    ALL_5_DISCIPLINES,
    ALL_14_STAGES,
    DEFAULT_ADVERSARIAL_CASES_PATH,
    DEFAULT_BENCHMARK_RECEIPT_PATH,
    DEFAULT_ERROR_ANALYSIS_PATH,
    DEFAULT_WORKFLOW_CASES_PATH,
    DEMO_ROOT,
    MANDATORY_11_METRICS,
    PROTOTYPE_DIR,
    compute_11_metrics,
    evaluate_adversarial_case_v3,
    evaluate_workflow_case_v3,
    load_adversarial_cases_v3,
    load_workflow_cases_v3,
    run_error_analysis_v3,
)


# ---------------------------------------------------------------------------
# 1. Dataset Provenance, Integrity & Coverage Tests
# ---------------------------------------------------------------------------

def test_workflow_dataset_schema_provenance_and_coverage():
    bundle = load_workflow_cases_v3()
    cases = bundle['cases']
    assert len(cases) >= 10
    assert bundle['total_cases'] == len(cases)

    disciplines = set()
    stages = set()
    source_types = set()
    required_fields = {
        'case_id', 'title', 'source_type', 'license', 'discipline',
        'study_type', 'input_sha256', 'expected', 'annotation_rationale',
        'evidence_locators', 'workflow_stages_covered',
    }

    for c in cases:
        assert required_fields.issubset(set(c.keys())), f"Missing fields in {c.get('case_id')}"
        assert c['source_type'] in (
            'real_open_access_paper',
            'real_paper_with_controlled_probe',
            'synthetic_controlled',
        )
        assert isinstance(c['input_sha256'], str) and len(c['input_sha256']) == 64
        assert len(c['evidence_locators']) >= 1
        assert len(c['annotation_rationale'].strip()) >= 15

        if c['source_type'] == 'synthetic_controlled':
            assert 'synthetic' in c['license'].lower()
            assert c['source_ref'] == 'synthetic_inline'
        else:
            assert 'cc by' in c['license'].lower()
            src_path = (DEMO_ROOT / c['source_ref']).resolve()
            assert src_path.exists(), f'Real paper file missing: {src_path}'
            actual_sha = hashlib.sha256(src_path.read_bytes()).hexdigest()
            assert c['input_sha256'] == actual_sha, f"SHA-256 mismatch on {c['case_id']}"

        disciplines.add(c['discipline'])
        stages.update(c['workflow_stages_covered'])
        source_types.add(c['source_type'])

    assert set(ALL_5_DISCIPLINES).issubset(disciplines)
    assert set(ALL_14_STAGES).issubset(stages)
    assert {'real_open_access_paper', 'real_paper_with_controlled_probe', 'synthetic_controlled'}.issubset(source_types)


def test_adversarial_dataset_covers_all_12_mandatory_scenarios():
    bundle = load_adversarial_cases_v3()
    cases = bundle['cases']
    assert len(cases) >= 12
    ids = [c['case_id'] for c in cases]
    for i in range(1, 13):
        assert f'ADV-{i:02d}' in ids
    for c in cases:
        for field in (
            'case_id', 'scenario_kind', 'source_type', 'license', 'discipline',
            'study_type', 'input_sha256', 'expected', 'annotation_rationale',
            'evidence_locators',
        ):
            assert field in c, f"Missing {field} in {c.get('case_id')}"
        assert len(c['input_sha256']) == 64


# ---------------------------------------------------------------------------
# 2. All 12 Adversarial Scenarios Live Execution (Parametrized)
# ---------------------------------------------------------------------------

_ADV_CASES = load_adversarial_cases_v3()['cases']


@pytest.mark.parametrize('adv_case', _ADV_CASES, ids=[c['case_id'] for c in _ADV_CASES])
def test_adversarial_case_passes_real_engine_invariants(adv_case, tmp_path):
    res = evaluate_adversarial_case_v3(adv_case, tmp_dir=tmp_path)
    assert res['passed'] is True, f"{adv_case['case_id']} failed: {res['notes']} | ev={res['evidence']}"
    assert res['predicted_defect'] == res['expected_defect']

    kind = adv_case['scenario_kind']
    ev = res['evidence']
    if kind == 'missing_research_design_honesty':
        assert all(v in ('not_reported', 'unverifiable') for v in ev['aspect_statuses'].values())
        assert ev['no_skipped_assertion'] is True
    elif kind == 'figure_text_numeric_contradiction':
        assert ev['conflict_class'] == 'numeric_conflict'
        assert ev['paragraph_id'] == 'P1'
        assert ev['provenance_tier'] == 'structured_extractable'
    elif kind == 'incomplete_literature_metadata_boundary':
        assert all(r['can_verify_fulltext'] is False for r in ev['records'])
    elif kind == 'shared_source_pseudo_independence':
        assert ev['independence_verified'] is False
        assert ev['independence_label_zh'] == '独立性未充分确认'
        assert ev['independent_consensus_allowed'] is False
    elif kind == 'fabricated_verbatim_quote_rejection':
        assert ev['valid'] is False
        assert ev['verbatim_verification_failed'] is True
        assert ev['sanitized_direct_quotes_count'] == 0
    elif kind == 'counter_review_no_independent_source':
        assert ev['independence_verified'] is False
        assert ev['independence_label_zh'] == '独立性未充分确认'
        assert ev['requires_human_review'] is True
        assert ev['majority_vote_used'] is False
    elif kind == 'unrelated_paragraph_edit_preserves_open_tickets':
        assert ev['affected_tickets_count'] == 0
        assert all(s == 'Awaiting Author' for s in ev['stored_ticket_statuses'])
    elif kind == 'flagged_paragraph_edited_defect_intact':
        assert ev['ticket_status_after_recheck'] == 'Unresolved'
        assert ev['closed'] is False
    elif kind == 'inapplicable_rule_study_type_exemption':
        assert all(v == 'not_applicable' for v in ev['inapplicable_rule_statuses'].values())
        assert ev['design_aspect_status']['randomization_blinding'] == 'not_applicable'
    elif kind == 'open_research_api_timeout_and_offline_block':
        assert ev['offline_fetch_status'] == 'offline_cache_miss'
        assert ev['timeout_fetch_status'] == 'network_timeout'
        assert ev['offline_can_verify_fulltext'] is False
        assert ev['timeout_can_verify_fulltext'] is False
    elif kind == 'insufficient_model_balance_402':
        assert ev['status'] != 'completed'
        assert ev['degraded'] is True
        assert ev['actual_model_calls'] == 0
        assert ev['actual_tokens'] is None
        assert ev['actual_cost_usd'] is None
    elif kind == 'interrupted_multi_expert_wal_pause_resume':
        assert ev['paused_status'] == 'paused'
        assert ev['resumed_status'] == 'completed'
        assert ev['resumed_from_wal'] is True
        assert len(ev['reused_completed_steps']) >= 1
        assert ev['duplicate_executions'] == 0


# ---------------------------------------------------------------------------
# 3. Workflow End-to-End Live Execution Tests (All 5 Disciplines & 14 Stages)
# ---------------------------------------------------------------------------

_WF_CASES = load_workflow_cases_v3()['cases']


@pytest.mark.parametrize('wf_case', _WF_CASES, ids=[c['case_id'] for c in _WF_CASES])
def test_workflow_case_executes_real_engines_and_invariants(wf_case, tmp_path):
    res = evaluate_workflow_case_v3(wf_case, tmp_dir=tmp_path)
    # Core invariants MUST hold on every single workflow case (including real papers with honest FP!)
    assert res['stage_details']['stage_13_submission_readiness']['predicts_acceptance'] is False
    assert res['stage_details']['stage_13_submission_readiness']['acceptance_probability'] is None
    assert res['stage_details']['stage_14_report_generation']['author_html_bytes'] > 100
    assert res['stage_details']['stage_14_report_generation']['author_markdown_bytes'] > 50
    assert res['stage_details']['stage_7_dynamic_expert_routing']['actual_model_calls'] == 0
    assert res['metric_signals']['false_consensus_occurred'] is False
    assert res['metric_signals']['evidence_covered'] is True

    # Post-Round-4 EA-02 remediation: ALL 14 workflow cases (including unmodified real SciFact PDF V8-WF-02)
    # pass cleanly with 0 false positives.
    if wf_case['case_id'] == 'V8-WF-02':
        assert res['expected_defect'] is False
        assert res['predicted_defect'] is False
        assert 'PG1-P1' not in res['defect_signals']['overstated_claims']
    assert res['passed'] is True, f"{wf_case['case_id']} failed: {res['notes']}"


# ---------------------------------------------------------------------------
# 4. Zero Case-ID Hardcoding & Dynamic Content Mutation Tests
# ---------------------------------------------------------------------------

def test_zero_case_id_hardcoding_in_benchmark_source():
    source_text = (PROTOTYPE_DIR / 'v8_benchmark_v3.py').read_text(encoding='utf-8')
    assert not re.search(r'\bV8-WF-\d{2}\b', source_text), 'Found hardcoded workflow case ID in v8_benchmark_v3.py!'
    assert not re.search(r'\bADV-\d{2}\b', source_text), 'Found hardcoded adversarial case ID in v8_benchmark_v3.py!'


def test_dynamic_case_id_randomization_produces_identical_verdicts(tmp_path):
    wf_case = copy.deepcopy(next(c for c in _WF_CASES if c['case_id'] == 'V8-WF-07'))
    orig_res = evaluate_workflow_case_v3(wf_case, tmp_dir=tmp_path / 'orig')
    wf_case['case_id'] = 'MUT-RANDOM-WF-9991'
    mut_res = evaluate_workflow_case_v3(wf_case, tmp_dir=tmp_path / 'mut')
    assert orig_res['predicted_defect'] == mut_res['predicted_defect']
    assert orig_res['defect_signals'] == mut_res['defect_signals']

    adv_case = copy.deepcopy(next(c for c in _ADV_CASES if c['case_id'] == 'ADV-02'))
    orig_adv = evaluate_adversarial_case_v3(adv_case, tmp_dir=tmp_path / 'aorig')
    adv_case['case_id'] = 'MUT-RANDOM-ADV-7773'
    mut_adv = evaluate_adversarial_case_v3(adv_case, tmp_dir=tmp_path / 'amut')
    assert orig_adv['predicted_defect'] == mut_adv['predicted_defect']
    assert orig_adv['evidence'] == mut_adv['evidence']


def test_dynamic_content_mutation_flips_engine_verdicts(tmp_path):
    # Mutation 1: Inject impossible p-value & causal overclaim into clean clinical RCT (V8-WF-08) -> False flips to True
    clean_rct = copy.deepcopy(next(c for c in _WF_CASES if c['case_id'] == 'V8-WF-08'))
    clean_rct['case_id'] = 'MUT-CLEAN-BEFORE'
    res_clean = evaluate_workflow_case_v3(clean_rct, tmp_dir=tmp_path / 'm1a')
    assert res_clean['predicted_defect'] is False

    mutated_rct = copy.deepcopy(clean_rct)
    mutated_rct['case_id'] = 'MUT-INJECTED-DEFECT'
    mutated_rct['input']['document']['manuscript']['paragraphs'][3]['text'] += ' Secondary check p = 1.42.'
    res_mut = evaluate_workflow_case_v3(mutated_rct, tmp_dir=tmp_path / 'm1b')
    assert res_mut['predicted_defect'] is True
    assert len(res_mut['defect_signals']['stat_conflicts']) >= 1

    # Mutation 2: Repair figure text contradiction in ADV-02 (89.0% -> 52.0%) -> True flips to False
    adv2 = copy.deepcopy(next(c for c in _ADV_CASES if c['case_id'] == 'ADV-02'))
    adv2['case_id'] = 'MUT-ADV2-REPAIRED'
    adv2['input']['document']['manuscript']['paragraphs'][0]['text'] = (
        'As illustrated in Figure 1, Cohort-A achieved a response rate of 52.0% (p < 0.001, n = 90).'
    )
    res_adv2 = evaluate_adversarial_case_v3(adv2, tmp_dir=tmp_path / 'm2')
    assert res_adv2['predicted_defect'] is False

    # Mutation 3: Replace fabricated quote in ADV-05 with actual verbatim quote from P4 -> True flips to False
    adv5 = copy.deepcopy(next(c for c in _ADV_CASES if c['case_id'] == 'ADV-05'))
    adv5['case_id'] = 'MUT-ADV5-GROUNDED'
    adv5['input']['expert_output']['direct_quotes'][0]['quote'] = (
        'Shorter sleep duration was correlated with cognitive decline'
    )
    res_adv5 = evaluate_adversarial_case_v3(adv5, tmp_dir=tmp_path / 'm3')
    assert res_adv5['predicted_defect'] is False
    assert res_adv5['evidence']['verified_quotes_count'] == 1


# ---------------------------------------------------------------------------
# 5. All 11 Mandatory Metrics & Honest Null Zero-Denominator Tests
# ---------------------------------------------------------------------------

def test_compute_11_metrics_returns_honest_none_on_zero_denominators():
    empty = compute_11_metrics([], stratum_label='empty')
    for m in MANDATORY_11_METRICS:
        assert empty[m] is None
    assert len(empty['metric_notes']) >= 6

    # Negative-only stratum -> TP+FN == 0 -> recall, f1, fnr MUST be None; precision is None if FP==0
    neg_only = compute_11_metrics([
        {
            'expected_defect': False,
            'predicted_defect': False,
            'passed': True,
            'metric_signals': {'human_review_applicable': True, 'human_review_flagged': True},
        }
    ], stratum_label='neg_only')
    assert neg_only['precision'] is None
    assert neg_only['recall'] is None
    assert neg_only['f1'] is None
    assert neg_only['fnr'] is None
    assert neg_only['fpr'] == 0.0
    assert neg_only['evidence_coverage'] is None
    assert neg_only['citation_grounding'] is None
    assert neg_only['independent_review_coverage'] is None
    assert neg_only['false_consensus_rate'] is None
    assert neg_only['uncertainty_calibration'] is None
    assert neg_only['human_review_rate'] == 1.0

    # Positive-only stratum -> FP+TN == 0 -> fpr MUST be None
    pos_only = compute_11_metrics([
        {
            'expected_defect': True,
            'predicted_defect': True,
            'passed': True,
            'metric_signals': {
                'evidence_applicable': True,
                'evidence_covered': True,
                'human_review_applicable': True,
                'human_review_flagged': True,
                'expected_uncertainty_tier': 'high',
                'observed_uncertainty_tier': 'high',
            },
        }
    ], stratum_label='pos_only')
    assert pos_only['precision'] == 1.0
    assert pos_only['recall'] == 1.0
    assert pos_only['f1'] == 1.0
    assert pos_only['fnr'] == 0.0
    assert pos_only['fpr'] is None
    assert pos_only['uncertainty_calibration'] == 1.0


def test_generated_benchmark_receipt_contains_all_11_metrics_and_strata():
    assert DEFAULT_BENCHMARK_RECEIPT_PATH.exists()
    receipt = json.loads(DEFAULT_BENCHMARK_RECEIPT_PATH.read_text(encoding='utf-8'))
    assert receipt['execution_guarantees']['llm_called'] is False
    assert receipt['execution_guarantees']['network_called'] is False
    assert receipt['execution_guarantees']['zero_case_id_hardcoding'] is True
    assert receipt['coverage']['all_5_disciplines_covered'] is True
    assert receipt['coverage']['all_14_stages_covered'] is True
    assert receipt['coverage']['workflow_cases_count'] == 14
    assert receipt['coverage']['adversarial_cases_count'] == 12

    for block_name in ('overall', 'adversarial_12', 'combined_all'):
        block = receipt[block_name]
        for m in MANDATORY_11_METRICS:
            assert m in block, f'Missing {m} in {block_name}'

    for disc in ALL_5_DISCIPLINES:
        assert disc in receipt['by_discipline']
        for m in MANDATORY_11_METRICS:
            assert m in receipt['by_discipline'][disc]

    for st in ('real_open_access_paper', 'real_paper_with_controlled_probe', 'synthetic_controlled'):
        assert st in receipt['by_source_type']
        for m in MANDATORY_11_METRICS:
            assert m in receipt['by_source_type'][st]

    # Verify honest null denominators in single-polarity real strata
    assert receipt['by_source_type']['real_open_access_paper']['recall'] is None
    assert receipt['by_source_type']['real_open_access_paper']['f1'] is None
    assert receipt['by_source_type']['real_open_access_paper']['fnr'] is None
    assert receipt['by_source_type']['real_paper_with_controlled_probe']['fpr'] is None
    assert receipt['adversarial_12']['passed_cases'] == 12


# ---------------------------------------------------------------------------
# 6. Live Active Error Analysis Engine & Receipt Verification
# ---------------------------------------------------------------------------

def test_active_error_analysis_live_probes_and_receipt():
    assert DEFAULT_ERROR_ANALYSIS_PATH.exists()
    stored = json.loads(DEFAULT_ERROR_ANALYSIS_PATH.read_text(encoding='utf-8'))
    live = run_error_analysis_v3()

    assert live['llm_called'] is False
    assert live['network_called'] is False
    assert live['total_probes'] >= 10
    # Frozen historical Round 3 baseline confirmed all 12 weaknesses before remediation;
    # live replay on Round 4 remediated engines confirms 0/12 weaknesses remain!
    assert stored['total_probes'] == live['total_probes']
    assert stored['confirmed_real_weaknesses'] == stored['total_probes']
    assert live['confirmed_real_weaknesses'] == 0
    assert live['real_paper_probes_count'] >= 4

    required_probe_fields = {
        'probe_id', 'target_engine', 'source_type', 'input_summary',
        'expected', 'actual_output', 'defect_confirmed', 'error_category',
        'root_cause', 'recommended_fix', 'regression_case_id',
    }
    for p in live['probes']:
        assert required_probe_fields.issubset(set(p.keys()))
        assert p['defect_confirmed'] is False, f"Probe {p['probe_id']} still reproduced defect after Round 4 fix"
        assert len(p['root_cause']) >= 20
        assert len(p['recommended_fix']) >= 20
