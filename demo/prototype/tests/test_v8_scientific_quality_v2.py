# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Comprehensive unit & integration tests for V8 Round 2 Direction D:
Deep Scientific Quality Engine V2 & Extensible 5-Discipline Rule Architecture.

Verifies:
  1. All 5 discipline rule packs (`biomedical`, `clinical`, `engineering_cs`,
     `physical_chem_materials`, `social_psych`), 14 mandatory rule fields,
     zero built-in rule conflicts, and 100% pass on embedded rule test_cases.
  2. SQLite WAL store: custom discipline registration, enable/disable,
     version history (`list_rule_versions`), conflict detection
     (`detect_rule_conflicts`), execution logging (`list_rule_executions`),
     and strict Candidate Rule Governance (model-proposed rules NEVER
     auto-activate; require passing regression tests + explicit `author` approval).
  3. Research Design Quality Audit (11 aspects): strict observational/ML/materials
     non-RCT fairness (`randomization_blinding == 'not_applicable'`) and
     honest `not_reported` / `unverifiable` reporting when info is absent.
  4. Statistical & Quantitative Method Audit V2 (12 items): mandatory 3-class
     epistemic boundaries (`A_deterministic_math`, `B_context_supported_method_concern`,
     `C_specialist_judgment_required`), raw-data honesty, multi-metric CI pairing.
  5. Claim Strength & Conclusion Boundary Analyzer V2: all 8 patterns, all 6 exact
     Claim Strength Levels, `requires_human_confirmation=True`,
     `misconduct_claimed=False`, `auto_rewrite_applied=False`, zero doc mutation.
  6. 10-Dimension Multi-Dimensional Assessment (`single_composite_score_suppressed=True`)
     & `build_quality_report_v2`.
  7. Targeted incremental recheck (`recheck_scientific_quality_v2`): selective
     re-evaluation vs carried-forward rules and resolved/persistent/new diffs.
  8. Independent 20-case benchmark (`v8_quality_v2_cases.json` & receipt),
     honest `null` on zero denominators, and dynamic mutation test proving
     ZERO case-ID hardcoding.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

_DEMO_ROOT = str(Path(__file__).resolve().parents[2])
if _DEMO_ROOT not in sys.path:
    sys.path.insert(0, _DEMO_ROOT)

from prototype.quality_rules import (
    BUILTIN_DISCIPLINE_MODULES,
    REQUIRED_RULE_FIELDS,
    QualityRuleStore,
    detect_rule_conflicts,
    evaluate_rule_on_document,
    load_builtin_discipline_packs,
    validate_rule_schema,
)
from prototype.scientific_quality_v2 import (
    DEFAULT_BENCHMARK_CASES_PATH,
    QUALITY_10_DIMENSIONS,
    RESEARCH_DESIGN_11_ASPECTS,
    SCHEMA_QUALITY_BENCHMARK_V2,
    SCHEMA_QUALITY_V2,
    STATISTICAL_12_ITEMS,
    VALID_CLAIM_STRENGTH_LEVELS,
    VALID_DIMENSION_ASSESSMENTS,
    VALID_STAT_EPISTEMIC_CLASSES,
    analyze_scientific_quality_v2,
    build_quality_report_v2,
    detect_discipline_and_study_type,
    recheck_scientific_quality_v2,
    run_quality_benchmark_v2,
)

_BENCHMARK_DIR = Path(__file__).resolve().parents[2] / 'evidence' / 'benchmark'
_RECEIPT_PATH = _BENCHMARK_DIR / 'v8_quality_v2_receipt.json'


def _make_doc(
    paragraphs: list[dict],
    *,
    title: str = 'Test Scientific Manuscript',
    experiment: dict | None = None,
    references: list[dict] | None = None,
    claim_scope: str = 'local',
) -> dict:
    return {
        'manuscript': {
            'title': title,
            'claim_scope': claim_scope,
            'paragraphs': paragraphs,
        },
        'experiment': experiment if experiment is not None else {
            'train_ids': [],
            'test_rows': [],
            'reported_accuracy': None,
            'sites': [],
        },
        'references': references if references is not None else [],
    }


def _make_valid_candidate_rule(
    rule_id: str = 'BIO-CAND-901',
    discipline: str = 'biomedical',
    version: str = '1.0.0',
    *,
    passing_tests: bool = True,
    status: str = 'active',
    enabled: bool = True,
    risk_level: str = 'medium',
) -> dict:
    return {
        'rule_id': rule_id,
        'discipline': discipline,
        'version': version,
        'title_zh': '冻存复苏细胞代次披露',
        'title_en': 'Cell Passage Number Disclosure',
        'applicable_study_types': ['experimental_bench'],
        'trigger_condition': {
            'always_when_applicable': False,
            'any_patterns': [r'\b(?:primary\s+hepatocytes|organoids?)\b'],
            'exclude_patterns': [],
            'description': '涉及类器官或原代肝细胞培养时触发。',
        },
        'required_evidence': ['报告培养代次范围（passage number）'],
        'evaluation_logic': {
            'mode': 'presence_audit',
            'satisfy_patterns': [r'\bpassage\s+(?:number\s*)?(?:P?\d+|\d+\s*[-–]\s*\d+)\b'],
            'partial_patterns': [r'\bpassaged\b'],
            'violation_patterns': [],
            'negation_patterns': [],
            'absent_status': 'not_reported',
            'description': '检查类器官或原代培养是否报告传代次数。',
        },
        'risk_level': risk_level,
        'evidence_sufficiency_requirement': '仅核查文本披露，未报告记为 not_reported。',
        'exceptions': [{'study_types': ['ml_benchmark'], 'reason': '非细胞培养研究不适用。'}],
        'source_basis': 'Nature Cell Biology Organoid Reporting Standard',
        'test_cases': [
            {
                'name': 'passage_reported',
                'study_type': 'experimental_bench',
                'text': 'Human intestinal organoids were used between passage 4-8 for all assays.',
                'expected_status': 'satisfied' if passing_tests else 'risk_detected',
            },
            {
                'name': 'passage_not_reported',
                'study_type': 'experimental_bench',
                'text': 'Human intestinal organoids were cultured in Matrigel droplets.',
                'expected_status': 'not_reported',
            },
        ],
        'updated_at': '2026-12-17T00:00:00Z',
        'requires_human_confirmation': True,
        'enabled': enabled,
        'status': status,
        'quality_dimensions': ['method_transparency', 'reproducibility_information'],
    }


class RulePacksAndStoreGovernanceTests(unittest.TestCase):
    def test_five_builtin_discipline_packs_schema_zero_conflicts_and_self_tests(self):
        disciplines, rules = load_builtin_discipline_packs()
        self.assertEqual(set(disciplines.keys()), set(BUILTIN_DISCIPLINE_MODULES))
        self.assertEqual(len(disciplines), 5)
        self.assertGreaterEqual(len(rules), 35)

        per_disc_counts = {d: 0 for d in BUILTIN_DISCIPLINE_MODULES}
        for rule in rules:
            for field in REQUIRED_RULE_FIELDS:
                self.assertIn(field, rule, f'Rule {rule.get("rule_id")} missing {field}')
            self.assertIn('enabled', rule)
            self.assertIn('status', rule)
            self.assertEqual(rule['status'], 'active')
            self.assertTrue(rule['enabled'])
            validate_rule_schema(rule)
            per_disc_counts[rule['discipline']] += 1

            # Execute every embedded rule test_case through shared evaluator
            self.assertGreaterEqual(len(rule['test_cases']), 2)
            for tc in rule['test_cases']:
                doc = _make_doc(
                    [{'id': 'p1', 'kind': 'paragraph', 'text': tc['text']}],
                    title=tc['name'],
                    experiment=tc.get('experiment', {}),
                )
                ev = evaluate_rule_on_document(rule, doc, study_type=tc['study_type'])
                self.assertEqual(
                    ev['status'],
                    tc['expected_status'],
                    f'Rule {rule["rule_id"]} test case {tc["name"]} failed: got {ev["status"]}',
                )

        for d, cnt in per_disc_counts.items():
            self.assertGreaterEqual(cnt, 7, f'Discipline {d} should have >= 7 rules')

        self.assertEqual(detect_rule_conflicts(rules), [])

    def test_sqlite_wal_store_enable_disable_versions_custom_discipline_and_conflict_detection(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / 'v8_quality_rules.sqlite3'
            store = QualityRuleStore(db_path)

            # Verify SQLite WAL mode
            conn = sqlite3.connect(db_path)
            try:
                mode = conn.execute('PRAGMA journal_mode').fetchone()[0]
            finally:
                conn.close()
            self.assertEqual(str(mode).lower(), 'wal')

            # Register a custom 6th discipline cleanly
            custom_disc = store.register_discipline(
                'earth_environmental',
                '地球与环境科学',
                label_en='Earth & Environmental Sciences',
                description='遥感采样、气候再分析数据与野外监测质量规则。',
            )
            self.assertEqual(custom_disc['discipline_id'], 'earth_environmental')
            self.assertFalse(custom_disc['is_builtin'])
            self.assertIn('earth_environmental', {d['discipline_id'] for d in store.list_disciplines()})

            # Enable / disable & version history
            disabled = store.set_rule_enabled('BIO-REP-001', False, actor='author', reason='Temporarily muted')
            self.assertFalse(disabled['enabled'])
            self.assertEqual(disabled['status'], 'disabled')
            self.assertNotIn('BIO-REP-001', {r['rule_id'] for r in store.list_rules(discipline='biomedical', enabled_only=True)})

            reenabled = store.set_rule_enabled('BIO-REP-001', True, actor='author', reason='Restored')
            self.assertTrue(reenabled['enabled'])
            self.assertEqual(reenabled['status'], 'active')
            versions = store.list_rule_versions('BIO-REP-001')
            self.assertEqual(len(versions), 3)  # initial seed + disable + enable

            # Conflict detection: duplicate rule_id + contradictory polarity + contradictory severity
            r_base = store.get_rule('CLIN-CAUS-007')
            r_dup = copy.deepcopy(r_base)
            r_dup['version'] = '1.0.1'
            dup_conflicts = detect_rule_conflicts([r_base, r_dup])
            self.assertTrue(any(c['conflict_type'] == 'duplicate_rule_id' for c in dup_conflicts))

            r_contra = copy.deepcopy(r_base)
            r_contra['rule_id'] = 'CLIN-CONTRA-999'
            r_contra['evaluation_logic']['satisfy_patterns'] = list(r_base['evaluation_logic']['violation_patterns'])
            r_contra['evaluation_logic']['violation_patterns'] = list(r_base['evaluation_logic']['satisfy_patterns'])
            pol_conflicts = detect_rule_conflicts([r_base, r_contra])
            self.assertTrue(any(c['conflict_type'] == 'contradictory_polarity' for c in pol_conflicts))

            r_sev = copy.deepcopy(r_base)
            r_sev['rule_id'] = 'CLIN-SEV-998'
            r_sev['risk_level'] = 'low'  # contradicts high on identical patterns
            sev_conflicts = detect_rule_conflicts([r_base, r_sev])
            self.assertTrue(any(c['conflict_type'] == 'contradictory_severity' for c in sev_conflicts))

    def test_candidate_rule_governance_blocks_model_auto_activation_and_untested_approval(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = QualityRuleStore(Path(tmp) / 'rules.sqlite3')

            # 1. Model-proposed candidate trying to sneak status='active', enabled=True MUST be forced into candidate/disabled!
            cand = store.submit_candidate_rule(
                _make_valid_candidate_rule('BIO-CAND-901', status='active', enabled=True),
                origin='model_proposed',
                proposer='llm_rule_drafter',
                notes='Proposed organoid passage rule',
            )
            self.assertEqual(cand['status'], 'candidate')
            self.assertFalse(cand['enabled'])
            self.assertFalse(cand['regression_passed'])
            self.assertIsNone(store.get_rule('BIO-CAND-901'))

            # 2. Non-author reviewers MUST be rejected with PermissionError
            with self.assertRaises(PermissionError):
                store.approve_candidate_rule(cand['candidate_id'], reviewer='model')
            with self.assertRaises(PermissionError):
                store.approve_candidate_rule(cand['candidate_id'], reviewer='agent')
            with self.assertRaises(PermissionError):
                store.approve_candidate_rule(cand['candidate_id'], reviewer='system')

            # 3. Even author CANNOT approve before regression tests pass!
            with self.assertRaises(ValueError):
                store.approve_candidate_rule(cand['candidate_id'], reviewer='author')

            # 4. Run regression tests -> passes -> author approval promotes to active!
            reg = store.run_candidate_regression_tests(cand['candidate_id'])
            self.assertTrue(reg['passed'])
            self.assertFalse(reg['auto_activated'])
            # Still NOT active in production before explicit author approval!
            self.assertIsNone(store.get_rule('BIO-CAND-901'))

            active = store.approve_candidate_rule(cand['candidate_id'], reviewer='author', note='Verified by PI')
            self.assertEqual(active['status'], 'active')
            self.assertTrue(active['enabled'])
            self.assertEqual(active['approved_by'], 'author')
            self.assertIsNotNone(store.get_rule('BIO-CAND-901'))

            # 5. Failing regression candidate CANNOT be approved even by author
            bad_cand = store.submit_candidate_rule(
                _make_valid_candidate_rule('BIO-CAND-BAD', passing_tests=False),
                origin='model_proposed',
            )
            bad_reg = store.run_candidate_regression_tests(bad_cand['candidate_id'])
            self.assertFalse(bad_reg['passed'])
            with self.assertRaises(ValueError):
                store.approve_candidate_rule(bad_cand['candidate_id'], reviewer='author')
            rejected = store.reject_candidate_rule(bad_cand['candidate_id'], reviewer='author', reason='Failed regression')
            self.assertEqual(rejected['status'], 'rejected')
            self.assertIsNone(store.get_rule('BIO-CAND-BAD'))


class ResearchDesignAndStatisticsV2Tests(unittest.TestCase):
    def test_research_design_11_aspects_observational_fairness_and_not_reported_honesty(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = QualityRuleStore(Path(tmp) / 'rules.sqlite3')
            # Observational study with NO randomization: MUST NOT be penalized!
            obs_doc = _make_doc([
                {'id': 'h1', 'kind': 'heading', 'text': 'Abstract'},
                {'id': 'p1', 'kind': 'paragraph', 'text': 'We conducted a retrospective observational cohort study of N = 1,800 patients from EHR records to examine whether biomarker X was associated with all-cause mortality.'},
                {'id': 'h2', 'kind': 'heading', 'text': 'Methods'},
                {'id': 'p2', 'kind': 'paragraph', 'text': 'Approved by IRB (IRB-2025-12) with waiver of informed consent. Inclusion criteria covered consecutive adults; multivariable Cox regression adjusted for age and comorbidities. Primary outcome was 30-day mortality.'},
                {'id': 'h3', 'kind': 'heading', 'text': 'Results'},
                {'id': 'p3', 'kind': 'paragraph', 'text': 'Biomarker X was associated with lower mortality (adjusted HR = 0.80, 95% CI [0.70, 0.92], p = 0.002).'},
                {'id': 'h4', 'kind': 'heading', 'text': 'Limitations'},
                {'id': 'p4', 'kind': 'paragraph', 'text': 'Limitations include retrospective observational design; residual confounding precludes causal inference, and future randomized controlled trials are needed.'},
            ], references=[{'id': 'r1', 'title': 'STROBE', 'doi': '10.1000/strobe', 'paragraph_id': 'p2'}])
            snapshot = copy.deepcopy(obs_doc)

            res = analyze_scientific_quality_v2(obs_doc, rule_store=store, project_id='prj_obs_test')
            self.assertEqual(res['schema'], SCHEMA_QUALITY_V2)
            self.assertEqual(obs_doc, snapshot)  # Zero mutation
            self.assertFalse(res['llm_called'])
            self.assertFalse(res['network_called'])
            self.assertFalse(res['auto_rewrite_applied'])
            self.assertFalse(res['misconduct_claimed'])

            # Auto-detected correctly even though Limitations mentions "future randomized controlled trials"
            self.assertEqual(res['discipline'], 'clinical')
            self.assertEqual(res['study_type'], 'observational')

            aspects = res['research_design']['aspects']
            self.assertEqual(len(aspects), 11)
            self.assertEqual(tuple(a['aspect_id'] for a in aspects), tuple(x[0] for x in RESEARCH_DESIGN_11_ASPECTS))
            by_aspect = {a['aspect_id']: a for a in aspects}
            self.assertEqual(by_aspect['randomization_blinding']['status'], 'not_applicable')
            self.assertFalse(by_aspect['randomization_blinding']['applicable'])

            rule_map = {r['rule_id']: r['status'] for r in res['rule_evaluations']}
            self.assertEqual(rule_map['CLIN-RAND-003'], 'not_applicable')
            self.assertEqual(rule_map['CLIN-REG-002'], 'not_applicable')
            self.assertFalse(res['has_substantive_quality_risk'])

            # Execution audit log persisted in SQLite WAL
            execs = store.list_rule_executions(project_id='prj_obs_test')
            self.assertEqual(len(execs), len(res['rule_evaluations']))

            # Sparse RCT missing allocation/blinding/registration -> honest `not_reported` (never accuses author of omitting execution)
            sparse_rct = _make_doc([
                {'id': 'p1', 'kind': 'paragraph', 'text': 'In this randomized controlled trial of 80 patients, drug A was compared with placebo.'},
            ])
            rct_res = analyze_scientific_quality_v2(sparse_rct, discipline='clinical', study_type='rct', rule_store=store)
            rct_aspects = {a['aspect_id']: a for a in rct_res['research_design']['aspects']}
            self.assertEqual(rct_aspects['randomization_blinding']['status'], 'not_reported')
            self.assertIn('不代表作者未执行', rct_aspects['randomization_blinding']['honesty_note'])

    def test_statistics_v2_12_items_and_three_mandatory_epistemic_classes(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = QualityRuleStore(Path(tmp) / 'rules.sqlite3')
            doc = _make_doc([
                {'id': 'h1', 'kind': 'heading', 'text': 'Methods'},
                {'id': 'p1', 'kind': 'paragraph', 'text': 'Total N = 100 patients (n = 60 in treatment and n = 55 in control) underwent 15 bivariate tests without multiple-comparison correction using Cox proportional hazards regression.'},
                {'id': 'h2', 'kind': 'heading', 'text': 'Results'},
                {'id': 'p2', 'kind': 'paragraph', 'text': 'In the treatment cohort (N = 100), mean = 50.0, SD = 10.0, SE = 3.0, 95% CI [48.0, 52.0]. Response rate was 6/8 (95.0%).'},
                {'id': 'p3', 'kind': 'paragraph', 'text': 'Adjusted HR = 1.30, 95% CI [0.85, 1.98], p = 0.012. Secondary score showed p = 1.45.'},
            ])
            res = analyze_scientific_quality_v2(doc, discipline='clinical', study_type='observational', rule_store=store)
            stats = res['statistics']
            self.assertEqual(stats['item_count'], 12)
            self.assertEqual(tuple(it['item_id'] for it in stats['items']), tuple(x[0] for x in STATISTICAL_12_ITEMS))
            self.assertFalse(stats['raw_data_verified'])
            self.assertEqual(stats['p_value_sole_reliability_policy'], 'never_judge_by_p_value_alone')

            seen_classes = set()
            for it in stats['items']:
                self.assertIn(it['epistemic_class'], VALID_STAT_EPISTEMIC_CLASSES)
                seen_classes.add(it['epistemic_class'])
            for chk in stats['detailed_checks']:
                self.assertIn(chk['epistemic_class'], VALID_STAT_EPISTEMIC_CLASSES)
                seen_classes.add(chk['epistemic_class'])
            self.assertEqual(seen_classes, set(VALID_STAT_EPISTEMIC_CLASSES))

            # Verify deterministic A-class conflicts detected (SE!=SD/sqrt(N), group sum 60+55!=100, 6/8!=95%, p>1, p vs CI null)
            conflict_types = {c['check_type'] for c in stats['detailed_checks'] if c['status'] == 'conflict'}
            self.assertIn('se_sd_sqrt_n_consistency', conflict_types)
            self.assertIn('subgroup_n_sum_consistency', conflict_types)
            self.assertIn('fraction_percentage_consistency', conflict_types)
            self.assertIn('p_value_bounds', conflict_types)
            self.assertIn('p_value_ci_null_consistency', conflict_types)


class ClaimLevelsDimensionsAndRecheckTests(unittest.TestCase):
    def test_all_six_claim_levels_ten_dimensions_and_report_builder(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = QualityRuleStore(Path(tmp) / 'rules.sqlite3')
            cases_payload = json.loads(DEFAULT_BENCHMARK_CASES_PATH.read_text(encoding='utf-8'))
            levels_seen: set[str] = set()
            sample_result = None

            for case in cases_payload['cases']:
                res = analyze_scientific_quality_v2(
                    case['document'],
                    discipline=case['discipline'],
                    study_type=case['study_type'],
                    figures_report=case.get('figures_report'),
                    rule_store=store,
                )
                if sample_result is None:
                    sample_result = res

                # Verify 10 independent quality dimensions (NO single composite score)
                qd = res['quality_dimensions']
                self.assertEqual(qd['dimension_count'], 10)
                self.assertTrue(qd['single_composite_score_suppressed'])
                self.assertFalse(qd['cross_discipline_comparable'])
                self.assertEqual(
                    tuple(d['dimension_id'] for d in qd['dimensions']),
                    tuple(x[0] for x in QUALITY_10_DIMENSIONS),
                )
                for dim in qd['dimensions']:
                    self.assertIn(dim['assessment'], VALID_DIMENSION_ASSESSMENTS)
                    self.assertIsInstance(dim['evidence_count'], int)
                    self.assertIsInstance(dim['unknowns'], list)
                    self.assertIsInstance(dim['risks'], list)
                    self.assertIsInstance(dim['applicable_rules'], list)
                    self.assertIsInstance(dim['requires_human_review'], bool)
                    self.assertGreaterEqual(dim['confidence'], 0.0)
                    self.assertLessEqual(dim['confidence'], 1.0)

                # Verify every claim carries exact 6-level classification & honesty flags
                for cl in res['claims']['claims']:
                    self.assertIn(cl['strength_level'], VALID_CLAIM_STRENGTH_LEVELS)
                    self.assertTrue(cl['paragraph_id'])
                    self.assertTrue(cl['verbatim_quote'])
                    self.assertTrue(cl['rationale'])
                    self.assertIs(cl['requires_human_confirmation'], True)
                    self.assertIs(cl['misconduct_claimed'], False)
                    self.assertIs(cl['auto_rewrite_applied'], False)
                    levels_seen.add(cl['strength_level'])

            # All 6 required Claim Strength Levels covered!
            self.assertEqual(levels_seen, set(VALID_CLAIM_STRENGTH_LEVELS))

            # Report builder produces structured summary, evidence table, and markdown
            report = build_quality_report_v2(sample_result)
            self.assertEqual(report['schema'], SCHEMA_QUALITY_V2)
            self.assertTrue(report['structured_summary']['single_composite_score_suppressed'])
            self.assertFalse(report['structured_summary']['misconduct_claimed'])
            self.assertGreater(len(report['evidence_table']), 0)
            self.assertIn('十维科研质量独立评估', report['markdown'])

    def test_targeted_recheck_resolves_fixed_findings_carries_forward_untouched_and_catches_new_bugs(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = QualityRuleStore(Path(tmp) / 'rules.sqlite3')
            draft_v1 = _make_doc([
                {'id': 'h1', 'kind': 'heading', 'text': 'Methods'},
                {'id': 'p_eth', 'kind': 'paragraph', 'text': 'This retrospective observational cohort study of 900 patients was approved by the Institutional Review Board (IRB-2025-55) with a waiver of informed consent.'},
                {'id': 'p_meth', 'kind': 'paragraph', 'text': 'Primary outcome was 30-day mortality from hospital EHR records.'},
                {'id': 'h2', 'kind': 'heading', 'text': 'Results'},
                {'id': 'p_res', 'kind': 'paragraph', 'text': 'Exposure was linked to lower mortality (OR = 0.74, 95% CI [0.58, 0.94], p = 0.014).'},
                {'id': 'h3', 'kind': 'heading', 'text': 'Conclusion'},
                {'id': 'p_concl', 'kind': 'paragraph', 'text': 'In this observational retrospective cohort, exposure prevents mortality and proves treatment efficacy.'},
            ], references=[{'id': 'r1', 'title': 'Cohort ref', 'doi': '10.1000/r1', 'paragraph_id': 'p_meth'}])

            prev = analyze_scientific_quality_v2(draft_v1, discipline='clinical', study_type='observational', rule_store=store)
            self.assertTrue(prev['has_substantive_quality_risk'])

            # Revision 1: fix p_meth (add multivariable confounder adjustment) and p_concl (downgrade causal overclaim); leave p_eth untouched!
            draft_v2 = copy.deepcopy(draft_v1)
            draft_v2['manuscript']['paragraphs'][2]['text'] = (
                'Primary outcome was 30-day mortality from EHR records. We adjusted for age, sex, and comorbidities using multivariable Cox regression and propensity score matching.'
            )
            draft_v2['manuscript']['paragraphs'][6]['text'] = (
                'In this retrospective observational cohort, exposure was associated with lower mortality; residual confounding precludes causal inference and prospective trials are needed.'
            )

            recheck = recheck_scientific_quality_v2(prev, draft_v2, rule_store=store)
            scope = recheck['recheck_scope']
            diff = recheck['recheck_diff']
            self.assertTrue(scope['targeted_recheck'])
            self.assertEqual(scope['changed_paragraph_ids'], ['p_concl', 'p_meth'])
            # Untouched satisfied (`CLIN-ETH-001`) and not_applicable (`CLIN-RAND-003`) rules carried forward!
            self.assertIn('CLIN-ETH-001', scope['carried_forward_rule_ids'])
            self.assertIn('CLIN-RAND-003', scope['carried_forward_rule_ids'])
            self.assertIn('CLIN-CAUS-007', scope['reevaluated_rule_ids'])
            self.assertIn('CLIN-STROBE-006', scope['reevaluated_rule_ids'])

            resolved_keys = {f['finding_key'] for f in diff['resolved_findings']}
            self.assertIn('rule:CLIN-CAUS-007', resolved_keys)
            self.assertIn('rule:CLIN-STROBE-006', resolved_keys)
            self.assertFalse(recheck['has_substantive_quality_risk'])

            # Revision 2: introduce a brand-new mathematical error (inverted 95% CI) in p_res -> caught in new_findings!
            draft_v3 = copy.deepcopy(draft_v2)
            draft_v3['manuscript']['paragraphs'][4]['text'] = (
                'Exposure was associated with lower mortality (OR = 0.74, 95% CI [0.94, 0.58], p = 0.014).'
            )
            recheck_bad = recheck_scientific_quality_v2(recheck, draft_v3, rule_store=store)
            new_keys = {f['finding_key'] for f in recheck_bad['recheck_diff']['new_findings']}
            self.assertTrue(any('ci_bounds_ordering' in k for k in new_keys))
            self.assertEqual(recheck_bad['recheck_scope']['changed_paragraph_ids'], ['p_res'])


class QualityBenchmarkV2Tests(unittest.TestCase):
    def test_20_case_benchmark_and_verified_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = QualityRuleStore(Path(tmp) / 'rules.sqlite3')
            receipt = run_quality_benchmark_v2(rule_store=store)

        self.assertEqual(receipt['schema'], SCHEMA_QUALITY_BENCHMARK_V2)
        self.assertFalse(receipt['llm_called'])
        self.assertFalse(receipt['network_called'])
        self.assertTrue(receipt['zero_case_id_hardcoding'])
        self.assertEqual(receipt['total_cases'], 20)
        self.assertEqual(receipt['passed_cases'], 20)
        self.assertTrue(receipt['all_passed'])

        overall = receipt['overall_metrics']
        self.assertEqual(overall['precision'], 1.0)
        self.assertEqual(overall['recall'], 1.0)
        self.assertEqual(overall['f1'], 1.0)
        self.assertEqual(overall['fpr'], 0.0)
        self.assertEqual(overall['fnr'], 0.0)
        self.assertEqual(overall['evidence_coverage'], 1.0)
        self.assertIsNotNone(overall['uncertainty_calibration'])

        # All 5 disciplines evaluated separately
        self.assertEqual(set(receipt['per_discipline_metrics'].keys()), set(BUILTIN_DISCIPLINE_MODULES))
        for disc, m in receipt['per_discipline_metrics'].items():
            self.assertEqual(m['total_cases'], 4, f'{disc} should have 4 cases')
            self.assertEqual(m['passed_cases'], 4, f'{disc} should pass all 4 cases')
            self.assertEqual(m['fpr'], 0.0, f'{disc} FPR should be 0.0')

        # Both source types clearly tracked
        self.assertEqual(set(receipt['per_source_type_metrics'].keys()), {'synthetic_controlled', 'open_corpus_adapted'})

        # Persisted receipt artifact exists and matches schema
        self.assertTrue(_RECEIPT_PATH.is_file())
        disk_receipt = json.loads(_RECEIPT_PATH.read_text(encoding='utf-8'))
        self.assertEqual(disk_receipt['schema'], SCHEMA_QUALITY_BENCHMARK_V2)
        self.assertEqual(disk_receipt['total_cases'], 20)
        self.assertTrue(disk_receipt['all_passed'])

    def test_zero_denominator_metrics_honestly_return_null_and_dynamic_mutation_proves_no_hardcoding(self):
        cases_payload = json.loads(DEFAULT_BENCHMARK_CASES_PATH.read_text(encoding='utf-8'))
        by_id = {c['case_id']: copy.deepcopy(c) for c in cases_payload['cases']}

        with tempfile.TemporaryDirectory() as tmp:
            store = QualityRuleStore(Path(tmp) / 'rules.sqlite3')

            # 1. Zero-denominator test: only 1 positive case (FP+TN == 0 -> fpr MUST be None; <2 uncertainty bins -> calibration MUST be None)
            pos_only_path = Path(tmp) / 'pos_only.json'
            pos_only_path.write_text(
                json.dumps({'cases': [by_id['V8-QUAL-01']]}, ensure_ascii=False),
                encoding='utf-8',
            )
            r_pos = run_quality_benchmark_v2(cases_path=pos_only_path, rule_store=store)
            self.assertIsNone(r_pos['overall_metrics']['fpr'])
            self.assertIsNone(r_pos['overall_metrics']['uncertainty_calibration'])

            # 2. Only 1 clean negative case (TP+FN == 0 -> recall, fnr, precision MUST be None!)
            neg_only_path = Path(tmp) / 'neg_only.json'
            neg_only_path.write_text(
                json.dumps({'cases': [by_id['V8-QUAL-05']]}, ensure_ascii=False),
                encoding='utf-8',
            )
            r_neg = run_quality_benchmark_v2(cases_path=neg_only_path, rule_store=store)
            self.assertIsNone(r_neg['overall_metrics']['recall'])
            self.assertIsNone(r_neg['overall_metrics']['fnr'])
            self.assertIsNone(r_neg['overall_metrics']['precision'])
            self.assertEqual(r_neg['overall_metrics']['fpr'], 0.0)

            # 3. Dynamic mutation test (ZERO case-ID hardcoding proof):
            # Take clean V8-QUAL-05, rename ID, inject causal overclaim + p=1.85 -> MUST flip to positive!
            mutated_dirty = copy.deepcopy(by_id['V8-QUAL-05'])
            mutated_dirty['case_id'] = 'DYN-MUT-DIRTY-999'
            mutated_dirty['document']['manuscript']['paragraphs'].extend([
                {'id': 'h_mut', 'kind': 'heading', 'text': 'Conclusion'},
                {
                    'id': 'p_mut',
                    'kind': 'paragraph',
                    'text': 'In this retrospective observational cohort, statin prevents mortality and proves treatment efficacy (p = 1.85).',
                },
            ])
            mutated_dirty['expected'] = {
                'has_quality_risk': True,
                'expect_deterministic_math_conflict': True,
                'required_claim_levels': ['Potentially Overstated'],
                'rule_outcomes': {'CLIN-CAUS-007': 'risk_detected', 'CLIN-RAND-003': 'not_applicable'},
            }

            # Take defective V8-QUAL-06, rename ID, fix causal wording + add STROBE multivariable adjustment -> MUST flip to clean negative!
            mutated_clean = copy.deepcopy(by_id['V8-QUAL-06'])
            mutated_clean['case_id'] = 'DYN-MUT-CLEAN-888'
            mutated_clean['document']['manuscript']['paragraphs'][1]['text'] = (
                'In this retrospective observational cohort study of 620 hospital patients from EHR records '
                '(IRB-2025-44, waiver of informed consent), inclusion criteria enrolled consecutive adults; '
                'the primary outcome was 90-day mortality, adjusted for age and comorbidities using multivariable Cox regression and propensity score matching.'
            )
            mutated_clean['document']['manuscript']['paragraphs'][5]['text'] = (
                'In this observational retrospective cohort, Supplement Z was associated with lower mortality; '
                'residual confounding precludes causal inference and prospective trials are needed.'
            )
            mutated_clean['expected'] = {
                'has_quality_risk': False,
                'rule_outcomes': {'CLIN-CAUS-007': 'satisfied', 'CLIN-STROBE-006': 'satisfied', 'CLIN-RAND-003': 'not_applicable'},
            }

            mut_path = Path(tmp) / 'mutated.json'
            mut_path.write_text(
                json.dumps({'cases': [mutated_dirty, mutated_clean]}, ensure_ascii=False),
                encoding='utf-8',
            )
            r_mut = run_quality_benchmark_v2(cases_path=mut_path, rule_store=store)
            self.assertTrue(r_mut['all_passed'], f'Mutation test failed: {r_mut["failure_cases"]}')
            self.assertEqual(r_mut['overall_metrics']['confusion_matrix'], {'tp': 1, 'fp': 0, 'tn': 1, 'fn': 0})


if __name__ == '__main__':
    unittest.main()
