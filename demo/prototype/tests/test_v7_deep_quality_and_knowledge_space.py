# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Unit & integration tests for V7 Deep Quality Engine and Cross-Paper Project Knowledge Space.

Verifies:
  1. Claim-Strength vs Evidence-Strength Matcher: all 6 epistemic mismatches (EN + ZH),
     strict `auto_rewrite_applied == False`, zero document mutation, negation guards.
  2. Extended Statistical Reporting Consistency Checker: extraction across prose/tables/figures,
     deterministic SE=SD/sqrt(N), 95% CI vs mean +/- z/t*SE, CI ordering, p-value bounds,
     p vs 95% CI null-crossing, raw-data boundary, biostatistician boundary, and mandatory
     4-class `verification_boundary`.
  3. Actionable Reproducibility Gap Checklist: all 8 Section-5.3 facets.
  4. 12-Area Pre-Submission Consistency Audit, Venue Template Diff Alert
     (`is_official_requirement == False`), and 9-Item Delivery Bundle Checker
     (`presence_does_not_imply_content_compliance == True`).
  5. Project Knowledge Space SQLite WAL store: additive coexistence with V5/V6 tables,
     hard epistemic gate blocking non-author writes to `confirmed_fact`, strict Project A vs
     Project B zero-leak isolation, and Cross-Manuscript Consistency Analyzer covering all 4
     mandatory `difference_classification` classes + excessive duplicate self-citation alerts.
"""
from __future__ import annotations

import copy
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest

_DEMO_ROOT = str(Path(__file__).resolve().parents[2])
if _DEMO_ROOT not in sys.path:
    sys.path.insert(0, _DEMO_ROOT)

from prototype.deep_quality_engine import (
    CONSISTENCY_12_AREAS,
    SCHEMA as DEEP_QUALITY_SCHEMA,
    SECTION_53_REPRO_FACETS,
    SUBMISSION_BUNDLE_ITEMS,
    VALID_CLAIM_RISK_TYPES,
    VALID_VERIFICATION_BOUNDARIES,
    analyze_claim_strength,
    audit_reproducibility_gaps,
    audit_statistical_reporting,
    check_submission_delivery_bundle,
    diff_venue_templates,
    run_deep_quality_audit,
)
from prototype.engine import sample_input
from prototype.project_knowledge_space import (
    SCHEMA as KNOWLEDGE_SCHEMA,
    VALID_ASSET_TYPES,
    VALID_DIFFERENCE_CLASSIFICATIONS,
    VALID_MEMORY_TYPES,
    ProjectKnowledgeSpaceStore,
    analyze_cross_manuscript_consistency,
)
from prototype.project_timeline import ProjectContextStore
from prototype.projects_store import ProjectWorkspaceStore
from prototype.venue_templates import BUILTIN_TEMPLATES, VenueTemplateStore


def _make_doc(paragraphs: list[dict], *, title: str = 'Test Study', experiment: dict | None = None, references: list[dict] | None = None, claim_scope: str = 'unspecified') -> dict:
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


class ClaimStrengthMatcherTests(unittest.TestCase):
    def test_detects_all_six_epistemic_mismatches_english_and_never_auto_rewrites(self):
        doc = _make_doc([
            {'id': 'h1', 'kind': 'heading', 'text': 'Abstract'},
            {'id': 'p_abs', 'kind': 'paragraph', 'text': 'We conducted a retrospective observational cohort study (N = 18 patients at a single-center clinic).'},
            {'id': 'h2', 'kind': 'heading', 'text': 'Methods'},
            {'id': 'p_meth', 'kind': 'paragraph', 'text': 'We performed bivariate Pearson correlation analysis and post-hoc exploratory subgroup analysis.'},
            {'id': 'h3', 'kind': 'heading', 'text': 'Results'},
            {'id': 'p_corr', 'kind': 'paragraph', 'text': 'Biomarker X was strongly associated with score Y (r = 0.42), which proves causation and directly produces recovery.'},
            {'id': 'p_obs', 'kind': 'paragraph', 'text': 'In this observational retrospective cohort, Drug Z prevents mortality and proves treatment efficacy.'},
            {'id': 'p_stat', 'kind': 'paragraph', 'text': 'Across N = 12,000 subjects, we found r = 0.06 (p < 0.001), representing a clinically transformative breakthrough with huge clinical impact.'},
            {'id': 'p_exp', 'kind': 'paragraph', 'text': 'Our post-hoc subgroup analysis definitively proves treatment benefit beyond doubt.'},
            {'id': 'h4', 'kind': 'heading', 'text': 'Limitations'},
            {'id': 'p_lim', 'kind': 'paragraph', 'text': 'Key limitations include no external validation, small cohort size (N = 18), and no control group.'},
            {'id': 'h5', 'kind': 'heading', 'text': 'Conclusion'},
            {'id': 'p_concl', 'kind': 'paragraph', 'text': 'In conclusion, our model generalizes to all patients universally and is ready for widespread clinical deployment.'},
        ])
        snapshot = copy.deepcopy(doc)

        res = analyze_claim_strength(doc)
        self.assertEqual(res['schema'], DEEP_QUALITY_SCHEMA)
        self.assertFalse(res['llm_called'])
        self.assertFalse(res['network_called'])
        self.assertFalse(res['auto_rewrite_applied'])
        # Document MUST NEVER be mutated
        self.assertEqual(doc, snapshot)

        found_types = {it['risk_type'] for it in res['items']}
        self.assertEqual(found_types, set(VALID_CLAIM_RISK_TYPES))

        required_fields = {
            'risk_id', 'risk_type', 'risk_level', 'locator', 'original_text',
            'risk_reason', 'evidence_basis', 'cautious_suggestion', 'auto_rewrite_applied',
        }
        for item in res['items']:
            self.assertTrue(required_fields.issubset(item.keys()))
            self.assertIn(item['risk_level'], ('high', 'medium', 'low'))
            self.assertIsInstance(item['locator'], str)
            self.assertTrue(item['locator'].startswith('p_'))
            self.assertTrue(item['original_text'])
            self.assertTrue(item['risk_reason'])
            self.assertTrue(item['evidence_basis'])
            self.assertTrue(item['cautious_suggestion'])
            self.assertIs(item['auto_rewrite_applied'], False)

    def test_detects_all_six_epistemic_mismatches_chinese(self):
        doc = _make_doc([
            {'id': 'h1', 'kind': 'heading', 'text': '方法'},
            {'id': 'c1', 'kind': 'paragraph', 'text': '本研究为单中心回顾性研究，纳入 16 例患者，开展相关性分析与事后分析。'},
            {'id': 'h2', 'kind': 'heading', 'text': '结果'},
            {'id': 'c2', 'kind': 'paragraph', 'text': '指标 A 与指标 B 呈显著正相关（r = 0.45），证明因果关系并直接导致临床改善。'},
            {'id': 'c3', 'kind': 'paragraph', 'text': '该回顾性队列研究表明该治疗导致症状消失，直接降低死亡率并证明疗效。'},
            {'id': 'c4', 'kind': 'paragraph', 'text': '在 5000 例大样本中效应量 d = 0.09（p < 0.01），带来颠覆性的重大突破和极大临床价值。'},
            {'id': 'c5', 'kind': 'paragraph', 'text': '探索性亚组分析充分确证了干预方案的有效性，构成决定性证明。'},
            {'id': 'h3', 'kind': 'heading', 'text': '局限性'},
            {'id': 'c6', 'kind': 'paragraph', 'text': '本研究局限性包括未进行外部验证、样本量较小且缺少对照组。'},
            {'id': 'h4', 'kind': 'heading', 'text': '结论'},
            {'id': 'c7', 'kind': 'paragraph', 'text': '综上所述，本方案对所有人群普遍适用，可直接推广至多中心广泛临床部署。'},
        ])
        res = analyze_claim_strength(doc)
        found_types = {it['risk_type'] for it in res['items']}
        self.assertEqual(found_types, set(VALID_CLAIM_RISK_TYPES))
        self.assertTrue(all(it['auto_rewrite_applied'] is False for it in res['items']))

    def test_negation_guards_prevent_false_positives_on_cautious_prose(self):
        doc = _make_doc([
            {'id': 'h1', 'kind': 'heading', 'text': 'Discussion'},
            {'id': 'p1', 'kind': 'paragraph', 'text': 'Although biomarker X is associated with Y (r = 0.35), correlation does not imply causation and cannot establish causality.'},
            {'id': 'p2', 'kind': 'paragraph', 'text': 'The small difference (d = 0.08, p = 0.02) is statistically significant but clinically negligible with limited clinical significance.'},
            {'id': 'p3', 'kind': 'paragraph', 'text': 'Our post-hoc subgroup analysis is hypothesis-generating only and requires prospective confirmatory trials.'},
            {'id': 'h2', 'kind': 'heading', 'text': 'Limitations'},
            {'id': 'p4', 'kind': 'paragraph', 'text': 'Limitations include no external validation and small cohort (N = 20).'},
            {'id': 'h3', 'kind': 'heading', 'text': 'Conclusion'},
            {'id': 'p5', 'kind': 'paragraph', 'text': 'Pending external validation in larger cohorts, these findings are not universally applicable.'},
        ])
        res = analyze_claim_strength(doc)
        self.assertEqual(res['summary']['total_risks'], 0)


class StatisticalReportingAuditTests(unittest.TestCase):
    def test_formula_recomputations_and_four_class_verification_boundaries(self):
        doc = _make_doc([
            {'id': 'p_ok', 'kind': 'paragraph', 'text': 'Control group (N = 100): mean = 50.0, SD = 10.0, SE = 1.0, 95% CI [48.04, 51.96]. Using an independent t-test, AUC = 0.88.'},
            {'id': 'p_se_bad', 'kind': 'paragraph', 'text': 'Treatment group (N = 100): mean = 60.0, SD = 10.0, SE = 2.5, 95% CI [58.0, 62.0].'},
            {'id': 'p_ci_order', 'kind': 'paragraph', 'text': 'Biomarker score mean = 25.0, 95% CI [28.0, 32.0].'},
            {'id': 'p_ci_inv', 'kind': 'paragraph', 'text': 'Secondary score 95% CI [18.0, 12.0].'},
            {'id': 'p_p_oob', 'kind': 'paragraph', 'text': 'Erroneous significance p = 1.35.'},
            {'id': 'p_p_ci_or', 'kind': 'paragraph', 'text': 'In Cox proportional hazards regression with Bonferroni multiple comparisons, HR = 1.35, 95% CI [0.85, 2.15], p = 0.012.'},
            {'id': 'p_p_ci_diff', 'kind': 'paragraph', 'text': 'Mean difference = 0.40, 95% CI [-0.20, 1.00], p = 0.018.'},
            {'id': 'p_p_ci_nonsig', 'kind': 'paragraph', 'text': 'Adjusted OR = 2.10, 95% CI [1.40, 3.15], p = 0.28.'},
            {
                'id': 't1',
                'kind': 'table',
                'text': 'Table 1: Model performance.',
                'table': {
                    'number': '1',
                    'headers': ['Model', 'N', 'SD', 'SE', 'AUC'],
                    'rows': [
                        ['Ours', '64', '8.0', '1.0', '0.88'],
                    ],
                },
            },
        ])
        figures_report = {
            'figures': [
                {'figure_id': 'Figure 2', 'caption': 'ROC curve showing AUC = 0.72', 'metrics': {'AUC': 0.72}},
            ]
        }

        res = audit_statistical_reporting(doc, figures_report=figures_report)
        self.assertEqual(res['schema'], DEEP_QUALITY_SCHEMA)
        self.assertFalse(res['llm_called'])
        self.assertFalse(res['summary']['raw_data_provided'])

        # Every check MUST have a valid 4-class verification_boundary
        self.assertGreater(len(res['checks']), 0)
        boundaries_seen = set()
        for chk in res['checks']:
            self.assertIn(chk['verification_boundary'], VALID_VERIFICATION_BOUNDARIES)
            boundaries_seen.add(chk['verification_boundary'])

        # All 4 mandatory boundaries hit in this rich test!
        self.assertEqual(boundaries_seen, set(VALID_VERIFICATION_BOUNDARIES))

        # Check specific deterministic mathematical conflicts
        by_loc_type = {(c['locator'], c['check_type']): c for c in res['checks']}
        self.assertEqual(by_loc_type[('p_ok', 'se_sd_sqrt_n_consistency')]['status'], 'consistent')
        self.assertEqual(by_loc_type[('p_ok', 'ci_mean_se_formula')]['status'], 'consistent')
        self.assertEqual(by_loc_type[('t1#row1', 'se_sd_sqrt_n_consistency')]['status'], 'consistent')

        self.assertEqual(by_loc_type[('p_se_bad', 'se_sd_sqrt_n_consistency')]['status'], 'conflict')
        self.assertEqual(by_loc_type[('p_se_bad', 'ci_mean_se_formula')]['status'], 'conflict')
        self.assertEqual(by_loc_type[('p_ci_order', 'ci_point_estimate_ordering')]['status'], 'conflict')
        self.assertEqual(by_loc_type[('p_ci_inv', 'ci_bounds_ordering')]['status'], 'conflict')
        self.assertEqual(by_loc_type[('p_p_oob', 'p_value_bounds')]['status'], 'conflict')
        self.assertEqual(by_loc_type[('p_p_ci_or', 'p_value_ci_null_consistency')]['status'], 'conflict')
        self.assertEqual(by_loc_type[('p_p_ci_diff', 'p_value_ci_null_consistency')]['status'], 'conflict')
        self.assertEqual(by_loc_type[('p_p_ci_nonsig', 'p_value_ci_null_consistency')]['status'], 'conflict')

        # Cross-source figure mismatch (prose/table AUC=0.88 vs Figure 2 AUC=0.72) -> consistency_check_only
        auc_cross = [c for c in res['checks'] if c['check_type'] == 'cross_source_auc_consistency']
        self.assertEqual(len(auc_cross), 1)
        self.assertEqual(auc_cross[0]['status'], 'conflict')
        self.assertEqual(auc_cross[0]['verification_boundary'], 'consistency_check_only')

        # Raw data boundary check explicitly refuses to claim raw recomputation
        raw_checks = [c for c in res['checks'] if c['verification_boundary'] == 'requires_raw_data']
        self.assertEqual(len(raw_checks), 1)
        self.assertEqual(raw_checks[0]['status'], 'not_recomputable')

        # Biostatistician review check triggered for Cox + Bonferroni
        bio_checks = [c for c in res['checks'] if c['verification_boundary'] == 'requires_biostatistician_review']
        self.assertEqual(len(bio_checks), 1)
        self.assertEqual(bio_checks[0]['status'], 'needs_review')

    def test_raw_test_rows_triggers_direct_recomputation(self):
        doc = sample_input()
        res = audit_statistical_reporting(doc)
        self.assertTrue(res['summary']['raw_data_provided'])
        raw_recomp = [c for c in res['checks'] if c['check_type'] == 'raw_test_rows_accuracy_recomputation']
        self.assertEqual(len(raw_recomp), 1)
        self.assertEqual(raw_recomp[0]['verification_boundary'], 'directly_recomputable')
        # sample.json reports 0.95 while actual 6/8 = 0.75 -> conflict
        self.assertEqual(raw_recomp[0]['status'], 'conflict')

    def test_small_n_t_critical_ci_is_accepted_as_consistent(self):
        # N=10, df=9 => t_0.975 = 2.2622, SD=3.1623 => SE=1.0, mean=20.0 => 95% CI [17.74, 22.26]
        doc = _make_doc([
            {'id': 'p_t', 'kind': 'paragraph', 'text': 'Small cohort (N = 10): mean = 20.0, SD = 3.1623, SE = 1.0, 95% CI [17.74, 22.26].'},
        ])
        res = audit_statistical_reporting(doc)
        by_type = {c['check_type']: c for c in res['checks']}
        self.assertEqual(by_type['se_sd_sqrt_n_consistency']['status'], 'consistent')
        self.assertEqual(by_type['ci_mean_se_formula']['status'], 'consistent')
        self.assertEqual(by_type['ci_point_estimate_ordering']['status'], 'consistent')


class ReproducibilityAndPreSubmissionTests(unittest.TestCase):
    def test_audit_reproducibility_gaps_covers_all_8_section_53_facets(self):
        doc = _make_doc([
            {'id': 'p1', 'kind': 'paragraph', 'text': 'Experiments ran on an NVIDIA A100 GPU with learning rate 1e-4, batch size 32, and random seed = 42.'},
            {'id': 'p2', 'kind': 'paragraph', 'text': 'We implemented models in PyTorch without listing exact version numbers, and data were available upon reasonable request.'},
            {'id': 'p3', 'kind': 'paragraph', 'text': 'Patients were recruited from MIMIC-IV; missing values were imputed and z-score normalized. Exclusion criteria removed 12 incomplete records.'},
        ])
        res = audit_reproducibility_gaps(doc)
        self.assertEqual(res['schema'], DEEP_QUALITY_SCHEMA)
        facets = [g['facet'] for g in res['gaps']]
        self.assertEqual(tuple(facets), SECTION_53_REPRO_FACETS)

        by_facet = {g['facet']: g for g in res['gaps']}
        self.assertEqual(by_facet['experimental_conditions']['detected_status'], 'detected')
        self.assertEqual(by_facet['key_parameters']['detected_status'], 'detected')
        self.assertEqual(by_facet['software_versions']['detected_status'], 'partial')
        self.assertEqual(by_facet['data_processing_steps']['detected_status'], 'detected')
        self.assertEqual(by_facet['exclusion_criteria']['detected_status'], 'detected')
        self.assertEqual(by_facet['sample_provenance']['detected_status'], 'detected')
        self.assertEqual(by_facet['statistical_methods']['detected_status'], 'not_detected')
        self.assertEqual(by_facet['code_data_access']['detected_status'], 'partial')

        for g in res['gaps']:
            self.assertIn(g['severity'], ('high', 'medium', 'low', 'info'))
            self.assertIn(g['detected_status'], ('detected', 'partial', 'not_detected'))
            self.assertIsInstance(g['evidence_locators'], list)
            self.assertTrue(g['remediation_action'])

    def test_diff_venue_templates_flags_changes_and_non_official_authority(self):
        old_tpl = copy.deepcopy(BUILTIN_TEMPLATES['generic_preprint_v1'])
        new_tpl = copy.deepcopy(BUILTIN_TEMPLATES['nature_portfolio_ref_v1'])
        new_tpl['version'] = '2.0'
        new_tpl['updated_at'] = '2026-12-14'

        diff = diff_venue_templates(old_tpl, new_tpl)
        self.assertEqual(diff['schema'], DEEP_QUALITY_SCHEMA)
        self.assertTrue(diff['has_changes'])
        self.assertEqual(diff['alert_level'], 'breaking')
        self.assertIs(diff['is_official_requirement'], False)
        self.assertIn('manuscript_word_limit', diff['affected_readiness_items'])
        self.assertIn('ethics_irb', diff['affected_readiness_items'])
        self.assertTrue(all(c['is_official_requirement'] is False for c in diff['changes']))

        # User custom template diff also strictly tags is_official_requirement: False
        custom_old = {'id': 'c1', 'version': '1.0', 'updated_at': '2026-11-01', 'template_authority': 'user_custom', 'constraints': {'max_words': 6000}, 'required_statements': ['ethics_irb'], 'requirements': []}
        custom_new = {'id': 'c1', 'version': '1.1', 'updated_at': '2026-12-10', 'template_authority': 'user_custom', 'constraints': {'max_words': 4000}, 'required_statements': ['ethics_irb', 'coi'], 'requirements': []}
        cdiff = diff_venue_templates(custom_old, custom_new)
        self.assertTrue(cdiff['has_changes'])
        self.assertIs(cdiff['is_official_requirement'], False)
        self.assertTrue(all(c['is_official_requirement'] is False for c in cdiff['changes']))

    def test_check_submission_delivery_bundle_9_items_and_honest_compliance_boundary(self):
        files = [
            {'name': 'main_manuscript.pdf', 'size_bytes': 240000},
            {'name': 'Figure_1.png', 'size_bytes': 85000},
            {'name': 'Supplementary_Info.pdf', 'size_bytes': 120000},
            {'name': 'cover_letter.docx', 'size_bytes': 15000},
            {'name': 'author_contributions_credit.pdf', 'size_bytes': 0},  # empty file warning!
            {'name': 'ethics_irb_approval.pdf', 'size_bytes': 95000},
            {'name': 'data_availability_statement.txt', 'size_bytes': 1200},
            {'name': 'coi_disclosure.pdf', 'size_bytes': 40000},
            {'name': 'rebuttal_letter.docx', 'size_bytes': 25000},
            {'name': 'helper_script.exe', 'size_bytes': 1024},  # disallowed ext warning!
        ]
        res = check_submission_delivery_bundle(files)
        self.assertEqual(res['schema'], DEEP_QUALITY_SCHEMA)
        self.assertIs(res['presence_does_not_imply_content_compliance'], True)
        self.assertEqual(len(res['items']), 9)
        self.assertEqual(tuple(it['item_id'] for it in res['items']), tuple(x[0] for x in SUBMISSION_BUNDLE_ITEMS))
        self.assertTrue(all(it['presence_does_not_imply_content_compliance'] is True for it in res['items']))

        by_id = {it['item_id']: it for it in res['items']}
        self.assertEqual(by_id['main_manuscript']['status'], 'present')
        self.assertEqual(by_id['author_statement']['status'], 'structural_warning')
        self.assertEqual(by_id['rebuttal_letter']['status'], 'present')
        self.assertGreaterEqual(res['summary']['structural_warning_count'], 2)

        # Missing required items check
        sparse = check_submission_delivery_bundle(['draft_manuscript.pdf'])
        self.assertIn('cover_letter', sparse['summary']['missing_required_items'])
        self.assertIn('coi_statement', sparse['summary']['missing_required_items'])
        self.assertIs(sparse['presence_does_not_imply_content_compliance'], True)

    def test_run_deep_quality_audit_12_areas_grounded(self):
        doc = _make_doc([
            {'id': 'h_abs', 'kind': 'heading', 'text': 'Abstract'},
            {'id': 'p_abs', 'kind': 'paragraph', 'text': 'We evaluate our method on 100 samples (AUC = 0.89).'},
            {'id': 'h_meth', 'kind': 'heading', 'text': 'Methods'},
            {'id': 'p_meth', 'kind': 'paragraph', 'text': 'Samples from MIMIC-IV were split into train/validation/test sets. We trained with PyTorch 2.3.0 on an A100 GPU with learning rate 1e-4 and seed = 42. Exclusion criteria removed 5 cases; z-score normalization applied. Independent t-test used.'},
            {'id': 'h_res', 'kind': 'heading', 'text': 'Results'},
            {'id': 'p_res', 'kind': 'paragraph', 'text': 'As shown in Table 1 and Figure 1, mean = 80.0, SD = 10.0, SE = 1.0, 95% CI [78.04, 81.96], AUC = 0.89.'},
            {'id': 't1', 'kind': 'table', 'text': 'Table 1: Performance summary.', 'table': {'number': '1', 'headers': ['Model', 'AUC'], 'rows': [['Ours', '0.89']]}},
            {'id': 'f1', 'kind': 'caption', 'text': 'Figure 1: ROC curve with AUC = 0.89.'},
            {'id': 'h_lim', 'kind': 'heading', 'text': 'Limitations'},
            {'id': 'p_lim', 'kind': 'paragraph', 'text': 'Limitations include retrospective single-center data.'},
            {'id': 'h_concl', 'kind': 'heading', 'text': 'Conclusion'},
            {'id': 'p_concl', 'kind': 'paragraph', 'text': 'In conclusion, these findings are encouraging pending external validation.'},
            {'id': 'p_stmt', 'kind': 'paragraph', 'text': 'Ethics approval IRB-2026-99. Data and code are publicly available at https://github.com/org/repo. Competing Interests: The authors declare no competing interests. Author Contributions: A.B. designed the study.'},
        ], references=[{'id': 'r1', 'title': 'Prior Study', 'doi': '10.1000/abc.1', 'paragraph_id': 'p_meth'}])

        report = run_deep_quality_audit(
            doc,
            venue_template_id='nature_portfolio_ref_v1',
            old_template=BUILTIN_TEMPLATES['generic_preprint_v1'],
            submission_files=['main_manuscript.pdf', 'Figure_1.png', 'cover_letter.pdf', 'author_statement.pdf', 'ethics_statement.pdf', 'data_statement.pdf', 'coi_statement.pdf'],
            rebuttal_report={'items': [{'finding_id': 'f_1', 'status': 'resolved'}]},
        )
        self.assertEqual(report['schema'], DEEP_QUALITY_SCHEMA)
        self.assertFalse(report['llm_called'])
        self.assertFalse(report['network_called'])
        self.assertFalse(report['auto_rewrite_applied'])

        areas = report['consistency_12_areas']['areas']
        self.assertEqual(len(areas), 12)
        self.assertEqual(tuple(a['area_id'] for a in areas), tuple(x[0] for x in CONSISTENCY_12_AREAS))
        self.assertIsNotNone(report['template_diff'])
        self.assertIs(report['template_diff']['is_official_requirement'], False)
        self.assertIsNotNone(report['delivery_bundle'])
        self.assertIs(report['delivery_bundle']['presence_does_not_imply_content_compliance'], True)

        # Also works cleanly on bundled sample_input()
        sample_report = run_deep_quality_audit(sample_input())
        self.assertEqual(len(sample_report['consistency_12_areas']['areas']), 12)

    def test_reproducibility_full_8_of_8_and_identical_template_diff_and_duplicate_bundle(self):
        full_doc = _make_doc([
            {'id': 'p1', 'kind': 'paragraph', 'text': 'Trained on NVIDIA H100 GPU with learning rate 3e-5, batch size 16, random seed = 2026.'},
            {'id': 'p2', 'kind': 'paragraph', 'text': 'Analysis used Python 3.11.6 and PyTorch 2.3.1. Data were recruited from UK Biobank and z-score normalized.'},
            {'id': 'p3', 'kind': 'paragraph', 'text': 'Exclusion criteria removed 34 incomplete entries. Statistical analysis used two-sided Mann-Whitney U test (alpha = 0.05). Code is publicly available at https://github.com/lunheng/repro.'},
        ])
        repro = audit_reproducibility_gaps(full_doc)
        self.assertEqual(repro['summary']['detected_count'], 8)
        self.assertEqual(repro['summary']['actionable_gap_count'], 0)

        same_tpl = copy.deepcopy(BUILTIN_TEMPLATES['acl_arr_nlp_ref_v1'])
        no_diff = diff_venue_templates(same_tpl, copy.deepcopy(same_tpl))
        self.assertFalse(no_diff['has_changes'])
        self.assertEqual(no_diff['alert_level'], 'none')
        self.assertIs(no_diff['is_official_requirement'], False)

        dup_bundle = check_submission_delivery_bundle({
            'main_manuscript': ['paper.pdf', 'paper.pdf'],
            'figures': 'Figure_1.png',
        })
        self.assertIs(dup_bundle['presence_does_not_imply_content_compliance'], True)
        self.assertTrue(any('同名文件' in w for w in dup_bundle['structural_warnings']))


class ProjectKnowledgeSpaceTests(unittest.TestCase):
    def test_wal_coexistence_hard_epistemic_gate_and_zero_leak_isolation(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / 'projects.sqlite3'

            # Initialize V5 + V6 + V7 stores on the exact same projects.sqlite3
            v5_store = ProjectWorkspaceStore(db_path)
            v6_ctx = ProjectContextStore(db_path)
            v6_tpl = VenueTemplateStore(db_path)
            v7_ks = ProjectKnowledgeSpaceStore(db_path)

            # Verify SQLite WAL mode and coexistence of V5 + V6 + V7 tables
            conn = sqlite3.connect(db_path)
            try:
                mode = conn.execute('PRAGMA journal_mode').fetchone()[0]
                tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            finally:
                conn.close()
            self.assertEqual(str(mode).lower(), 'wal')
            for expected_table in (
                'projects', 'project_sessions', 'custom_checklist',  # V5
                'project_timeline_events', 'project_annotations', 'project_settings', 'venue_custom_templates',  # V6
                'project_knowledge_assets', 'project_research_memory',  # V7
            ):
                self.assertIn(expected_table, tables)

            # Create V5 projects & verify untouched after V7 writes
            proj_a = v5_store.create_project('Alpha Oncology Study', venue_target='Nature Medicine')
            proj_b = v5_store.create_project('Beta NLP Study', venue_target='ACL 2026')
            pid_a, pid_b = proj_a['id'], proj_b['id']
            v6_ctx.add_annotation(pid_a, 'p1', 'V6 note intact')
            v6_tpl.create_custom_template(name='Alpha Custom', project_id=pid_a)

            # Register assets across all 8 asset types in Project A
            created_assets = {}
            for atype in VALID_ASSET_TYPES:
                created_assets[atype] = v7_ks.register_asset(
                    pid_a, atype, f'Alpha {atype}', version_label='v1',
                    metadata={'domain': 'oncology'},
                )
            asset_b = v7_ks.register_asset(pid_b, 'manuscript', 'Beta Draft', version_label='v1')

            # Strict asset isolation Project A vs Project B
            a_ids = {a['asset_id'] for a in v7_ks.list_assets(pid_a)}
            b_ids = {a['asset_id'] for a in v7_ks.list_assets(pid_b)}
            self.assertEqual(len(a_ids), len(VALID_ASSET_TYPES))
            self.assertEqual(b_ids, {asset_b['asset_id']})
            self.assertTrue(a_ids.isdisjoint(b_ids))
            self.assertIsNone(v7_ks.get_asset(pid_b, created_assets['manuscript']['asset_id']))
            self.assertFalse(v7_ks.delete_asset(pid_b, created_assets['manuscript']['asset_id']))

            # Cross-project parent_asset_id link MUST be rejected
            with self.assertRaises(ValueError):
                v7_ks.register_asset(pid_b, 'revision', 'Hijacked Rev', parent_asset_id=created_assets['manuscript']['asset_id'])

            # Empty project_id MUST raise ValueError
            with self.assertRaises(ValueError):
                v7_ks.list_assets('')
            with self.assertRaises(ValueError):
                v7_ks.list_memories('')

            # --- HARD EPISTEMIC GATE TESTS ---
            # 1. Non-author (`agent`, `system`) writing `confirmed_fact` MUST be rejected
            with self.assertRaises(PermissionError):
                v7_ks.add_memory(pid_a, 'confirmed_fact', 'Model guessed this is true', actor='agent')
            with self.assertRaises(PermissionError):
                v7_ks.add_memory(pid_a, 'confirmed_fact', 'System inferred this fact', actor='system')

            # 2. Explicit downgrade mode (`downgrade_on_gate=True`) downgrades to `hypothesis` + `unverified`
            downgraded = v7_ks.add_memory(
                pid_a, 'confirmed_fact', 'Model hypothesis about biomarker mechanism',
                actor='agent', source_locator='p4', downgrade_on_gate=True,
            )
            self.assertEqual(downgraded['memory_type'], 'hypothesis')
            self.assertEqual(downgraded['verification_status'], 'unverified')
            self.assertTrue(downgraded['metadata']['epistemic_gate_downgraded'])
            self.assertEqual(downgraded['metadata']['requested_memory_type'], 'confirmed_fact')

            # 3. Non-author CANNOT promote hypothesis to confirmed_fact via update_memory or confirm_memory_as_author
            with self.assertRaises(PermissionError):
                v7_ks.update_memory(pid_a, downgraded['memory_id'], actor='agent', memory_type='confirmed_fact')
            with self.assertRaises(PermissionError):
                v7_ks.confirm_memory_as_author(pid_a, downgraded['memory_id'], actor='agent')
            with self.assertRaises(PermissionError):
                v7_ks.confirm_memory_as_author(pid_a, downgraded['memory_id'], actor='system')

            # 4. Author CAN write all 7 memory types including `confirmed_fact` & promote hypotheses
            author_fact = v7_ks.add_memory(
                pid_a, 'confirmed_fact', 'Primary cohort has N=200 after IRB-approved screening.',
                actor='author', source_locator='p2', source_asset_id=created_assets['manuscript']['asset_id'],
            )
            self.assertEqual(author_fact['memory_type'], 'confirmed_fact')
            self.assertEqual(author_fact['verification_status'], 'author_confirmed')

            promoted = v7_ks.confirm_memory_as_author(pid_a, downgraded['memory_id'], actor='author', note='Verified against lab notebook.')
            self.assertEqual(promoted['memory_type'], 'confirmed_fact')
            self.assertEqual(promoted['verification_status'], 'author_confirmed')

            # 5. Non-author CANNOT tamper with an existing confirmed_fact
            with self.assertRaises(PermissionError):
                v7_ks.update_memory(pid_a, author_fact['memory_id'], actor='agent', content='Tampered')

            # Verify all remaining memory types work
            for mtype in VALID_MEMORY_TYPES:
                if mtype == 'confirmed_fact':
                    continue
                v7_ks.add_memory(pid_a, mtype, f'Entry for {mtype}', actor='system' if mtype == 'verified_evidence' else 'author')

            # Cross-project source_asset_id link MUST be rejected
            with self.assertRaises(ValueError):
                v7_ks.add_memory(pid_b, 'open_issue', 'Cross-link attempt', actor='author', source_asset_id=created_assets['manuscript']['asset_id'])

            # Strict memory isolation Project A vs Project B
            mem_b = v7_ks.add_memory(pid_b, 'open_issue', 'Beta open issue only', actor='author')
            self.assertNotIn(mem_b['memory_id'], {m['memory_id'] for m in v7_ks.list_memories(pid_a)})
            self.assertEqual([m['memory_id'] for m in v7_ks.list_memories(pid_b)], [mem_b['memory_id']])
            self.assertIsNone(v7_ks.get_memory(pid_b, author_fact['memory_id']))
            self.assertFalse(v7_ks.delete_memory(pid_b, author_fact['memory_id']))

            # V5/V6 data completely preserved
            self.assertEqual(len(v5_store.list_projects()), 2)
            self.assertEqual(len(v6_ctx.list_annotations(pid_a)), 1)

    def test_cross_manuscript_consistency_all_4_classifications_self_citation_and_isolation(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / 'projects.sqlite3'
            ks = ProjectKnowledgeSpaceStore(db_path)
            pid_a = 'prj_alpha_001'
            pid_b = 'prj_beta_002'

            # Case 1: true_conflict (same cohort, same phase, same metric, unexplained version numeric shift)
            ms_v1 = {
                'title': 'Sepsis Predictor Study',
                'version_label': 'v1',
                'authors': ['Alice Zhang', 'Bob Li'],
                'document': _make_doc(
                    [
                        {'id': 'p1', 'text': 'This prospective cohort study evaluated N = 200 patients from MIMIC-IV.'},
                        {'id': 'p2', 'text': 'Our model achieved macro-F1 = 88.5% on the test set.'},
                        {'id': 'p3', 'text': 'Consistent with our previous work, biomarker X dramatically accelerates sepsis triage across emergency wards.'},
                    ],
                    title='Sepsis Predictor Study',
                    references=[{
                        'id': 'R1', 'title': 'Early Sepsis Triage Biomarkers', 'authors': ['Alice Zhang'],
                        'year': 2024, 'doi': '10.1000/zhang.2024.01', 'paragraph_id': 'p3',
                    }],
                ),
            }
            ms_v2 = {
                'title': 'Sepsis Predictor Study',
                'version_label': 'v2',
                'authors': ['Alice Zhang', 'Bob Li'],
                'document': _make_doc(
                    [
                        {'id': 'p1', 'text': 'This prospective cohort study evaluated N = 260 patients from MIMIC-IV.'},
                        {'id': 'p2', 'text': 'Our model achieved macro-F1 = 81.2% on the test set.'},
                        {'id': 'p3', 'text': 'Consistent with our previous work, biomarker X dramatically accelerates sepsis triage across emergency wards.'},
                    ],
                    title='Sepsis Predictor Study',
                    references=[{
                        'id': 'R1', 'title': 'Early Sepsis Triage Biomarkers', 'authors': ['Alice Zhang'],
                        'year': 2024, 'doi': '10.1000/zhang.2024.01', 'paragraph_id': 'p3',
                    }],
                ),
            }
            res_conflict = analyze_cross_manuscript_consistency(pid_a, [ms_v1, ms_v2])
            self.assertEqual(res_conflict['schema'], KNOWLEDGE_SCHEMA)
            self.assertTrue(res_conflict['isolation_verified'])
            self.assertGreaterEqual(res_conflict['summary']['true_conflict_count'], 2)
            self.assertGreaterEqual(res_conflict['summary']['excessive_self_citation_alerts'], 1)
            dims_seen = {d['dimension'] for d in res_conflict['differences']}
            self.assertIn('version_numeric_shift', dims_seen)
            self.assertIn('shared_citation', dims_seen)

            # Case 2: different_study_phase (pilot phase vs validation phase)
            ms_pilot = {
                'title': 'Pilot Biomarker Trial',
                'version_label': 'pilot',
                'document': _make_doc([
                    {'id': 'p1', 'text': 'In the pilot phase (N = 40 patients), AUROC = 0.78.'},
                ], title='Pilot Biomarker Trial'),
            }
            ms_val = {
                'title': 'Validation Biomarker Trial',
                'version_label': 'validation',
                'document': _make_doc([
                    {'id': 'p1', 'text': 'In the validation phase (N = 220 patients), AUROC = 0.87.'},
                ], title='Validation Biomarker Trial'),
            }
            res_phase = analyze_cross_manuscript_consistency(pid_a, [ms_pilot, ms_val])
            self.assertGreaterEqual(res_phase['summary']['different_study_phase_count'], 2)
            self.assertEqual(res_phase['summary']['true_conflict_count'], 0)

            # Case 3: different_cohort_or_sample (small test set / pediatric vs large test set / adult)
            ms_small = {
                'title': 'Pediatric Small Test Set Analysis',
                'document': _make_doc([
                    {'id': 'p1', 'text': 'Evaluated on the pediatric small test set (N = 50), accuracy = 82.0%.'},
                ], title='Pediatric Small Test Set Analysis'),
            }
            ms_large = {
                'title': 'Adult Large Test Set Analysis',
                'document': _make_doc([
                    {'id': 'p1', 'text': 'Evaluated on the adult large test set (N = 500), accuracy = 91.5%.'},
                ], title='Adult Large Test Set Analysis'),
            }
            res_cohort = analyze_cross_manuscript_consistency(pid_a, [ms_small, ms_large])
            self.assertGreaterEqual(res_cohort['summary']['different_cohort_or_sample_count'], 2)
            self.assertEqual(res_cohort['summary']['true_conflict_count'], 0)

            # Case 4: different_statistical_definition (macro-F1 vs micro-F1; mean vs median; ITT vs per-protocol)
            ms_def_a = {
                'title': 'Paper A Metric Definition',
                'document': _make_doc([
                    {'id': 'p1', 'text': 'Model achieved macro-F1 = 79.4%, mean age = 56.2, and ITT OR = 0.78.'},
                ], title='Paper A Metric Definition'),
            }
            ms_def_b = {
                'title': 'Paper B Metric Definition',
                'document': _make_doc([
                    {'id': 'p1', 'text': 'Model achieved micro-F1 = 87.2%, median age = 51.0, and per-protocol OR = 0.62.'},
                ], title='Paper B Metric Definition'),
            }
            res_def = analyze_cross_manuscript_consistency(pid_a, [ms_def_a, ms_def_b])
            self.assertGreaterEqual(res_def['summary']['different_statistical_definition_count'], 3)
            self.assertEqual(res_def['summary']['true_conflict_count'], 0)

            # Verify every single difference across all 4 runs uses a valid 4-class classification
            for run in (res_conflict, res_phase, res_cohort, res_def):
                for d in run['differences']:
                    self.assertIn(d['difference_classification'], VALID_DIFFERENCE_CLASSIFICATIONS)

            # Case 5: SQLite stored manuscripts & zero cross-project leakage
            ks.register_asset(pid_a, 'manuscript', 'Alpha v1', version_label='v1', document=ms_v1['document'])
            ks.register_asset(pid_a, 'manuscript_version', 'Alpha v2', version_label='v2', document=ms_v2['document'])
            ks.register_asset(pid_b, 'manuscript', 'Beta Only Paper', version_label='v1', document=ms_def_a['document'])

            db_res_a = ks.analyze_cross_manuscript_consistency(pid_a)
            db_res_b = ks.analyze_cross_manuscript_consistency(pid_b)
            self.assertEqual(db_res_a['manuscript_count'], 2)
            self.assertEqual(db_res_b['manuscript_count'], 1)
            self.assertEqual(db_res_b['summary']['total_differences'], 0)

            # Reject mismatched project_id inside explicit manuscripts argument
            with self.assertRaises(ValueError):
                analyze_cross_manuscript_consistency(pid_a, [{'project_id': pid_b, 'document': ms_v1['document']}])

    def test_cross_manuscript_chinese_phase_cohort_and_definition_classification(self):
        pid = 'prj_zh_001'
        zh_pilot = {
            'title': '先导研究稿件',
            'document': _make_doc([
                {'id': 'p1', 'text': '先导阶段共纳入 35 例患者，宏平均 F1 = 76.0%。'},
            ], title='先导研究稿件'),
        }
        zh_val = {
            'title': '验证阶段稿件',
            'document': _make_doc([
                {'id': 'p1', 'text': '验证阶段共纳入 240 例患者，微平均 F1 = 85.4%。'},
            ], title='验证阶段稿件'),
        }
        res = analyze_cross_manuscript_consistency(pid, [zh_pilot, zh_val])
        classes = {d['difference_classification'] for d in res['differences']}
        self.assertIn('different_study_phase', classes)
        self.assertIn('different_statistical_definition', classes)
        self.assertEqual(res['summary']['true_conflict_count'], 0)


if __name__ == '__main__':
    unittest.main()
