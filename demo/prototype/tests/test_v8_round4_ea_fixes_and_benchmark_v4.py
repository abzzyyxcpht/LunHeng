# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Comprehensive Round 4 verification tests for LunHeng V8.0:
- All 12 Round 3 Error Analysis fixes (EA-01..EA-12, 5 P0 + 7 P1)
- All 10 NEW hard Benchmark V4 cases (V8-V4-01..V8-V4-10)
- Frozen Round 3 artifacts integrity & before-vs-after Benchmark V4 comparison
- Static + Dynamic Zero Case-ID Hardcoding & Content Mutation Verification
- All 11 Mandatory Evaluation Metrics & Honest Null Zero-Denominator Enforcement
- Benchmark V4 Receipt & EA Remediation Receipt Schema/Content Verification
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
)
from prototype.v8_benchmark_v4 import (
    DEFAULT_EA_REMEDIATION_RECEIPT_PATH,
    DEFAULT_V4_CASES_PATH,
    DEFAULT_V4_RECEIPT_PATH,
    SCHEMA_BENCHMARK_V4_CASES,
    SCHEMA_BENCHMARK_V4_RECEIPT,
    SCHEMA_EA_REMEDIATION_RECEIPT,
    VALID_PRIORITY_TIERS,
    evaluate_v4_case,
    load_v4_cases_bundle,
)

_V4_BUNDLE = load_v4_cases_bundle()
_EA_CASES = _V4_BUNDLE['ea_regression_cases']
_V4_HARD_CASES = _V4_BUNDLE['v4_new_hard_cases']


# ---------------------------------------------------------------------------
# 1. Dataset Provenance, SHA-256 Integrity & Frozen V3 Baseline Verification
# ---------------------------------------------------------------------------

def test_v4_cases_bundle_schema_provenance_and_sha256():
    assert _V4_BUNDLE['schema'] == SCHEMA_BENCHMARK_V4_CASES
    assert len(_EA_CASES) == 12
    assert len(_V4_HARD_CASES) == 10
    assert _V4_BUNDLE['ea_regression_cases_count'] == 12
    assert _V4_BUNDLE['v4_new_hard_cases_count'] == 10

    ea_ids = [c['case_id'] for c in _EA_CASES]
    for i in range(1, 13):
        assert f'REG-R3-EA{i:02d}' in ea_ids

    v4_ids = [c['case_id'] for c in _V4_HARD_CASES]
    for i in range(1, 11):
        assert f'V8-V4-{i:02d}' in v4_ids

    required_common = {
        'case_id', 'title', 'source_type', 'license', 'source_ref',
        'discipline', 'study_type', 'input_sha256', 'eval_kind',
        'input', 'expected', 'annotation_rationale', 'evidence_locators',
    }
    disciplines_seen = set()

    for c in _EA_CASES + _V4_HARD_CASES:
        assert required_common.issubset(set(c.keys())), f"Missing fields in {c.get('case_id')}"
        assert isinstance(c['input_sha256'], str) and len(c['input_sha256']) == 64
        assert len(c['evidence_locators']) >= 1
        assert len(c['annotation_rationale'].strip()) >= 15
        disciplines_seen.add(c['discipline'])

        if c['source_type'] == 'synthetic_controlled':
            assert 'synthetic' in c['license'].lower()
            raw = json.dumps(c['input'], ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')
            assert c['input_sha256'] == hashlib.sha256(raw).hexdigest(), f"Input SHA mismatch on {c['case_id']}"
        else:
            assert 'cc by' in c['license'].lower()
            src_path = (DEMO_ROOT / c['source_ref']).resolve()
            assert src_path.exists(), f"Missing real paper file for {c['case_id']}: {src_path}"
            assert c['input_sha256'] == hashlib.sha256(src_path.read_bytes()).hexdigest()

    # All 5 disciplines covered across V4 new hard cases
    hard_discs = {c['discipline'] for c in _V4_HARD_CASES}
    assert set(ALL_5_DISCIPLINES).issubset(hard_discs)
    assert set(ALL_5_DISCIPLINES).issubset(disciplines_seen)

    # Triage tiers on EA cases
    p_counts = {t: 0 for t in VALID_PRIORITY_TIERS}
    for c in _EA_CASES:
        assert c['priority_tier'] in VALID_PRIORITY_TIERS
        assert c.get('fix_files')
        assert len(str(c.get('fix_summary') or '')) >= 15
        p_counts[c['priority_tier']] += 1
    assert p_counts['P0'] == 5
    assert p_counts['P1'] == 7


def test_frozen_round3_artifacts_remain_unmodified_historical_baselines():
    for path in (
        DEFAULT_WORKFLOW_CASES_PATH,
        DEFAULT_ADVERSARIAL_CASES_PATH,
        DEFAULT_BENCHMARK_RECEIPT_PATH,
        DEFAULT_ERROR_ANALYSIS_PATH,
    ):
        assert path.exists(), f'Frozen Round 3 artifact missing: {path}'

    r3_rec = json.loads(DEFAULT_BENCHMARK_RECEIPT_PATH.read_text(encoding='utf-8'))
    assert r3_rec['overall']['total_cases'] == 14
    assert r3_rec['overall']['passed_cases'] == 13
    assert r3_rec['combined_all']['total_cases'] == 26
    assert r3_rec['combined_all']['passed_cases'] == 25

    r3_ea = json.loads(DEFAULT_ERROR_ANALYSIS_PATH.read_text(encoding='utf-8'))
    assert r3_ea['total_probes'] == 12
    assert r3_ea['confirmed_real_weaknesses'] == 12


# ---------------------------------------------------------------------------
# 2. All 12 EA Remediation Regression Cases Live Execution
# ---------------------------------------------------------------------------

@pytest.mark.parametrize('ea_case', _EA_CASES, ids=[c['case_id'] for c in _EA_CASES])
def test_ea_remediation_regression_case_passes(ea_case, tmp_path):
    res = evaluate_v4_case(ea_case, tmp_dir=tmp_path)
    assert res['passed'] is True, f"{ea_case['case_id']} failed: {res['notes']} | ev={res['evidence']}"
    assert res['predicted_defect'] == res['expected_defect']

    ev = res['evidence']
    pid = ea_case['probe_id']
    if pid == 'EA-01':
        assert ev['discipline'] == 'engineering_cs'
        assert ev['study_type'] == 'ml_benchmark'
        assert ev['active_rules_evaluated'] >= 1
        assert ev['all_na_override_uncertainty_tier'] == 'high'
    elif pid == 'EA-02':
        assert ev['total_overstated_count'] == 0
    elif pid == 'EA-03':
        assert ev['total_overstated_count'] == 0
        assert len(ev['targets']) == 2
    elif pid == 'EA-04':
        assert 'p_value_bounds' not in ev['conflict_check_types']
        assert any(abs(v - 0.001) < 1e-6 for v in ev['extracted_p_values_sample'])
    elif pid == 'EA-05':
        assert ev['total_overstated_count'] == 0
    elif pid == 'EA-06':
        assert ev['discipline'] == 'clinical'
        assert ev['study_type'] == 'observational'
    elif pid == 'EA-07':
        assert ev['total_overstated_count'] >= 1
        assert 'P6' in ev['targets'][0]['overstated_paragraphs']
    elif pid == 'EA-08':
        assert {'p_value_bounds', 'ci_bounds_ordering', 'subgroup_n_sum_consistency'}.issubset(set(ev['conflict_check_types']))
    elif pid == 'EA-09':
        assert 'ci_point_estimate_ordering' not in ev['conflict_check_types']
        assert ev['conflict_count'] == 0
    elif pid == 'EA-10':
        assert ev['conflicts_count'] == 0
        assert ev['secondary_unrotated_y_unit'] == 'ms'
    elif pid == 'EA-11':
        assert ev['pair_results'][0]['conflict_class'] == 'indeterminate'
        assert ev['pair_results'][0]['precision_difference_detected'] is True
    elif pid == 'EA-12':
        assert ev['ascii_verified'] is True
        assert ev['ligature_verified'] is True
        assert ev['fabricated_verified'] is False
        assert ev['fabricated_reason_code'] == 'span_unbound'


# ---------------------------------------------------------------------------
# 3. All 10 New Hard Benchmark V4 Cases Live Execution
# ---------------------------------------------------------------------------

@pytest.mark.parametrize('hard_case', _V4_HARD_CASES, ids=[c['case_id'] for c in _V4_HARD_CASES])
def test_v4_new_hard_case_passes(hard_case, tmp_path):
    res = evaluate_v4_case(hard_case, tmp_dir=tmp_path)
    assert res['passed'] is True, f"{hard_case['case_id']} failed: {res['notes']} | ev={res['evidence']}"
    assert res['predicted_defect'] == res['expected_defect']

    ev = res['evidence']
    kind = hard_case['eval_kind']
    if kind == 'workflow_e2e_hard':
        assert ev['predicts_acceptance'] is False
    elif kind == 'low_quality_ocr_honesty':
        assert ev['uncertainty_tier'] == 'high'
        assert ev['raw_data_verified'] is False
        assert any(lv in ('Not Verifiable', 'Insufficient Evidence') for lv in ev['claim_strength_levels'])
    elif kind == 'ambiguous_citation_boundary':
        assert all(v == 'unverifiable' for v in ev['verification_verdicts'])
        assert all(r['can_verify_fulltext'] is False for r in ev['candidate_records'])
    elif kind == 'cross_paper_conflict_pair_contrast':
        by_lbl = {p['label']: p for p in ev['pair_results']}
        assert by_lbl['true_conflict_opposite_non_overlapping_ci']['conflict_class'] == 'true_evidence_conflict'
        assert by_lbl['true_conflict_opposite_non_overlapping_ci']['disjoint_ci'] is True
        assert by_lbl['compatible_precision_difference']['conflict_class'] == 'indeterminate'
        assert by_lbl['compatible_precision_difference']['precision_difference_detected'] is True
    elif kind == 'incomplete_evidence_boundary':
        assert ev['raw_data_verified'] is False
        assert ev['can_verify_fulltext'] is False
        assert ev['uncertainty_tier'] == 'high'
    elif kind == 'hallucinated_model_override_blocked':
        assert ev['expert_output_valid'] is False
        assert ev['verbatim_verification_failed'] is True
        assert ev['authority_violations_count'] >= 1
        assert ev['sanitized_quotes_count'] == 0
        assert set(ev['blocked_closing_actors']) == {'model', 'agent'}
        assert ev['ticket_status_after_override_attempt'] != 'Resolved'
        assert ev['audit_chain_valid'] is True
    elif kind == 'similar_not_equivalent_evidence':
        classes = [p['conflict_class'] for p in ev['pair_results']]
        assert 'population_difference' in classes
        assert 'condition_difference' in classes
        assert 'true_evidence_conflict' not in classes
    elif kind == 'expert_disagreement_preserved':
        assert ev['majority_vote_used'] is False
        assert ev['adjudication_status'] == 'disputed_preserved'
        assert ev['independent_consensus_allowed'] is False
        assert ev['requires_human_review'] is True
    elif kind == 'post_revision_evidence_invalidation':
        assert ev['prior_anchor_verified_before'] is True
        assert ev['prior_anchor_verified_after'] is False
        assert ev['prior_anchor_after_reason_code'] == 'span_unbound'
        assert 'P2' in ev['targeted_paragraph_ids']
        assert 'P1' in ev['skipped_unchanged_paragraph_ids']
        assert {'ci_bounds_ordering', 'p_value_bounds'}.issubset(set(ev['new_stat_conflicts']))


# ---------------------------------------------------------------------------
# 4. Zero Case-ID Hardcoding (Static Regex + Dynamic Randomization + Mutation)
# ---------------------------------------------------------------------------

def test_zero_case_id_hardcoding_in_v4_benchmark_source():
    source_text = (PROTOTYPE_DIR / 'v8_benchmark_v4.py').read_text(encoding='utf-8')
    assert not re.search(r'\bV8-WF-\d{2}\b', source_text), 'Hardcoded V3 workflow ID found in v8_benchmark_v4.py!'
    assert not re.search(r'\bADV-\d{2}\b', source_text), 'Hardcoded V3 adversarial ID found in v8_benchmark_v4.py!'
    assert not re.search(r'\bREG-R3-EA\d{2}\b', source_text), 'Hardcoded EA regression ID found in v8_benchmark_v4.py!'
    assert not re.search(r'\bV8-V4-\d{2}\b', source_text), 'Hardcoded V4 hard-case ID found in v8_benchmark_v4.py!'
    assert not re.search(r'\bEA-\d{2}\b', source_text), 'Hardcoded EA probe ID found in v8_benchmark_v4.py!'


def test_dynamic_case_id_randomization_produces_identical_verdicts(tmp_path):
    ea_case = copy.deepcopy(next(c for c in _EA_CASES if c['case_id'] == 'REG-R3-EA08'))
    orig_ea = evaluate_v4_case(ea_case, tmp_dir=tmp_path / 'ea_orig')
    ea_case['case_id'] = 'MUT-RAND-EA-8821'
    ea_case['probe_id'] = 'RAND-PROBE-88'
    mut_ea = evaluate_v4_case(ea_case, tmp_dir=tmp_path / 'ea_mut')
    assert orig_ea['predicted_defect'] == mut_ea['predicted_defect']
    assert orig_ea['evidence'] == mut_ea['evidence']

    hard_case = copy.deepcopy(next(c for c in _V4_HARD_CASES if c['case_id'] == 'V8-V4-05'))
    orig_h = evaluate_v4_case(hard_case, tmp_dir=tmp_path / 'h_orig')
    hard_case['case_id'] = 'MUT-RAND-V4-4499'
    mut_h = evaluate_v4_case(hard_case, tmp_dir=tmp_path / 'h_mut')
    assert orig_h['predicted_defect'] == mut_h['predicted_defect']
    assert orig_h['evidence'] == mut_h['evidence']


def test_dynamic_content_mutation_flips_verdicts_across_ea_and_v4_cases(tmp_path):
    # Mutation 1: Remove negation from EA-05 EN & ZH disclaimers -> False flips to True!
    ea5 = copy.deepcopy(next(c for c in _EA_CASES if c['case_id'] == 'REG-R3-EA05'))
    ea5['case_id'] = 'MUT-EA05-REMOVE-NEGATION'
    ea5['input']['targets'][0]['document']['manuscript']['paragraphs'][5]['text'] = (
        'In conclusion, our observational findings definitively prove that short sleep causes cognitive decline.'
    )
    ea5['input']['targets'][1]['document']['manuscript']['paragraphs'][5]['text'] = (
        '综上所述，本研究结果直接证明短睡眠导致认知下降。'
    )
    res_ea5 = evaluate_v4_case(ea5, tmp_dir=tmp_path / 'mut_ea5')
    assert res_ea5['predicted_defect'] is True
    assert res_ea5['evidence']['total_overstated_count'] == 2

    # Mutation 2: Repair all 3 stat errors in EA-08 -> True flips to False!
    ea8 = copy.deepcopy(next(c for c in _EA_CASES if c['case_id'] == 'REG-R3-EA08'))
    ea8['case_id'] = 'MUT-EA08-REPAIRED'
    ea8['input']['document']['manuscript']['paragraphs'][1]['text'] = (
        'We enrolled n = 100 patients (50 males and 50 females) across two hospitals.'
    )
    ea8['input']['document']['manuscript']['paragraphs'][3]['text'] = (
        'Mean response rate was 85.0% (95% CI: 81.5% - 88.2%, p = 0.04).'
    )
    res_ea8 = evaluate_v4_case(ea8, tmp_dir=tmp_path / 'mut_ea8')
    assert res_ea8['predicted_defect'] is False
    assert res_ea8['evidence']['conflict_count'] == 0

    # Mutation 3: Inject impossible p-value into clean social psych longitudinal case V8-V4-02 -> False flips to True!
    v4_02 = copy.deepcopy(next(c for c in _V4_HARD_CASES if c['case_id'] == 'V8-V4-02'))
    v4_02['case_id'] = 'MUT-V4-02-BAD-P'
    v4_02['input']['document']['manuscript']['paragraphs'][3]['text'] += ' Additional check p = 1.48.'
    res_v4_02 = evaluate_v4_case(v4_02, tmp_dir=tmp_path / 'mut_v4_02')
    assert res_v4_02['predicted_defect'] is True
    assert 'p_value_bounds' in res_v4_02['evidence']['stat_conflict_types']

    # Mutation 4: Keep P2 unchanged in V8-V4-10 -> anchor stays verified and predicted_defect flips True -> False!
    v4_10 = copy.deepcopy(next(c for c in _V4_HARD_CASES if c['case_id'] == 'V8-V4-10'))
    v4_10['case_id'] = 'MUT-V4-10-UNCHANGED'
    v4_10['input']['revised_document'] = copy.deepcopy(v4_10['input']['original_document'])
    res_v4_10 = evaluate_v4_case(v4_10, tmp_dir=tmp_path / 'mut_v4_10')
    assert res_v4_10['predicted_defect'] is False
    assert res_v4_10['evidence']['prior_anchor_verified_after'] is True


# ---------------------------------------------------------------------------
# 5. Generated Benchmark V4 Receipt & EA Remediation Receipt Verification
# ---------------------------------------------------------------------------

def test_generated_benchmark_v4_receipt_structure_metrics_and_separation():
    assert DEFAULT_V4_RECEIPT_PATH.exists(), 'v8_round4_benchmark_v4_receipt.json was not generated!'
    receipt = json.loads(DEFAULT_V4_RECEIPT_PATH.read_text(encoding='utf-8'))

    assert receipt['schema'] == SCHEMA_BENCHMARK_V4_RECEIPT
    guar = receipt['execution_guarantees']
    assert guar['llm_called'] is False
    assert guar['network_called'] is False
    assert guar['actual_model_calls'] == 0
    assert guar['actual_tokens'] is None
    assert guar['actual_cost_usd'] is None
    assert guar['zero_case_id_hardcoding'] is True
    assert guar['frozen_v3_artifacts_unmodified'] is True
    assert guar['zero_denominator_returns_null'] is True

    # Verify frozen Round 3 SHA-256 digests still match files on disk
    for fname, recorded_sha in receipt['frozen_v3_digests'].items():
        actual_sha = hashlib.sha256((DEFAULT_V4_RECEIPT_PATH.parent / fname).read_bytes()).hexdigest()
        assert recorded_sha == actual_sha, f'Frozen V3 artifact digest mismatch: {fname}'

    cov = receipt['coverage']
    assert cov['v3_workflow_cases_count'] == 14
    assert cov['v3_adversarial_cases_count'] == 12
    assert cov['ea_remediation_cases_count'] == 12
    assert cov['v4_new_hard_cases_count'] == 10
    assert cov['total_cases_count'] == 48
    assert cov['all_5_disciplines_covered'] is True
    assert cov['all_14_stages_covered'] is True

    # Clearly separated before vs after vs EA vs V4-new vs combined blocks
    v3_before = receipt['v3_baseline_before_fixes']
    assert v3_before['workflow_14']['passed_cases'] == 13
    assert v3_before['workflow_14']['total_cases'] == 14
    assert v3_before['combined_26']['passed_cases'] == 25
    assert v3_before['combined_26']['total_cases'] == 26
    assert v3_before['error_analysis_confirmed_weaknesses'] == 12

    v3_after = receipt['v3_replayed_after_fixes']
    assert v3_after['workflow_14']['passed_cases'] == 14
    assert v3_after['workflow_14']['fpr'] == 0.0
    assert v3_after['adversarial_12']['passed_cases'] == 12
    assert v3_after['combined_26']['passed_cases'] == 26
    assert v3_after['combined_26']['fpr'] == 0.0

    ea_blk = receipt['ea_remediation_12']
    assert ea_blk['total_cases'] == 12
    assert ea_blk['passed_cases'] == 12
    assert ea_blk['live_error_analysis_weaknesses_remaining'] == 0

    hard_blk = receipt['v4_new_hard_cases']
    assert hard_blk['total_cases'] == 10
    assert hard_blk['passed_cases'] == 10
    assert hard_blk['fpr'] == 0.0
    assert hard_blk['fnr'] == 0.0

    comb = receipt['v4_combined_all']
    assert comb['total_cases'] == 48
    assert comb['passed_cases'] == 48
    assert comb['precision'] == 1.0
    assert comb['recall'] == 1.0
    assert comb['f1'] == 1.0
    assert comb['fpr'] == 0.0
    assert comb['fnr'] == 0.0
    assert comb['false_consensus_rate'] == 0.0

    for block in (v3_after['workflow_14'], v3_after['combined_26'], ea_blk, hard_blk, comb):
        for m in MANDATORY_11_METRICS:
            assert m in block, f'Missing metric {m}'

    # Verify honest null on zero-denominator strata across blocks (never fabricated 0.0 / 1.0)
    assert comb['by_source_type']['real_paper_with_controlled_probe']['fpr'] is None
    assert ea_blk['independent_review_coverage'] is None
    assert ea_blk['false_consensus_rate'] is None
    assert ea_blk['by_source_type']['real_open_access_paper']['recall'] is None
    assert ea_blk['by_source_type']['real_open_access_paper']['f1'] is None
    assert ea_blk['by_source_type']['real_open_access_paper']['fnr'] is None
    assert hard_blk['by_discipline']['engineering_cs']['fpr'] is None
    assert hard_blk['by_discipline']['social_psych']['recall'] is None
    for blk in (v3_after['workflow_14'], v3_after['adversarial_12'], v3_after['combined_26'], ea_blk, hard_blk, comb):
        for strata_group in (blk.get('by_source_type') or {}, blk.get('by_discipline') or {}):
            for stratum_metrics in strata_group.values():
                cm = stratum_metrics['confusion_matrix']
                if cm['tp'] + cm['fp'] == 0:
                    assert stratum_metrics['precision'] is None
                if cm['tp'] + cm['fn'] == 0:
                    assert stratum_metrics['recall'] is None
                    assert stratum_metrics['fnr'] is None
                if cm['fp'] + cm['tn'] == 0:
                    assert stratum_metrics['fpr'] is None
    for disc in ALL_5_DISCIPLINES:
        assert disc in comb['by_discipline']


def test_generated_ea_remediation_receipt_covers_all_12_triage_and_before_after():
    assert DEFAULT_EA_REMEDIATION_RECEIPT_PATH.exists(), 'v8_round4_ea_remediation_receipt.json missing!'
    rec = json.loads(DEFAULT_EA_REMEDIATION_RECEIPT_PATH.read_text(encoding='utf-8'))

    assert rec['schema'] == SCHEMA_EA_REMEDIATION_RECEIPT
    assert rec['llm_called'] is False
    assert rec['network_called'] is False
    assert rec['before_summary']['total_probes'] == 12
    assert rec['before_summary']['confirmed_real_weaknesses'] == 12
    assert rec['after_summary']['total_probes'] == 12
    assert rec['after_summary']['remaining_weaknesses'] == 0
    assert rec['after_summary']['regression_cases_passed'] == 12
    assert rec['after_summary']['remediated_count'] == 12

    assert rec['triage_summary']['P0'] == {'total': 5, 'remediated': 5}
    assert rec['triage_summary']['P1'] == {'total': 7, 'remediated': 7}
    assert rec['triage_summary']['P2'] == {'total': 0, 'remediated': 0}
    assert rec['triage_summary']['P3'] == {'total': 0, 'remediated': 0}

    assert len(rec['items']) == 12
    for item in rec['items']:
        assert item['priority_tier'] in ('P0', 'P1', 'P2', 'P3')
        assert item['before_round3']['defect_confirmed'] is True
        assert item['after_round4_live_probe']['defect_confirmed'] is False
        assert item['after_round4_regression_case']['passed'] is True
        assert item['remediated'] is True
        assert len(item['fix_files']) >= 1
        assert len(item['root_cause']) >= 15
