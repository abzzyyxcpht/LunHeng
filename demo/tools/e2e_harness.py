"""End-to-end author-loop harness for the frozen pre-review holdout cohorts.

The harness drives the real deterministic engine through a complete author
loop and measures what the system actually did. Labels never steer an
outcome: they are read only when the finished run is scored.

Arms
----
R0        first review of the untouched case input (rules-only).
EXPLAIN   the author submits prose only; the uploaded material is unchanged.
FIX       the author applies one mechanical repair; the material changes.
ABLATION  full re-review versus targeted re-review over the same material.

Protocol rules enforced by this module
---------------------------------------
* Repair materials are built by mechanical rules only. No prose is rewritten
  by hand and no repair is chosen after seeing an outcome.
* A repair counts as usable only when it changes the material *and* the
  recomputed engine check for that defect class becomes ``clear``. The check
  is recomputed by the engine itself, never asserted here.
* The frozen cohorts are measured once. Prompt, threshold and repair logic
  are developed against ``prototype/data/panel_dev_cases.json`` only.
* Every measurement records its own numerator and denominator.
"""
from __future__ import annotations

import copy
import hashlib
import json
import platform
import re
import sys
import time
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

_HERE = Path(__file__).resolve()
DEMO_ROOT = _HERE.parents[1]
PROJECT_ROOT = DEMO_ROOT.parent
if str(DEMO_ROOT) not in sys.path:
    sys.path.insert(0, str(DEMO_ROOT))

from prototype.engine import (ROLE_NAMES, audit_role, compare_reported_accuracy,  # noqa: E402
                              digest, rebuttal as targeted_rebuttal,
                              review as rules_review, validate_input, verify_review)

PROTOCOL_VERSION = 'lunheng.e2e-protocol.v1'
EVIDENCE_SCHEMA = 'lunheng.e2e-benchmark.v1'

# Fixed author submissions. They are identical for every case, so no case can
# be treated more favourably than another by its own wording.
AUTHOR_EXPLANATION = (
    '作者说明：本轮只提交文字说明，没有修改任何结构化实验记录、逐行预测或引用元数据。'
    '文字说明不是证据，请按同一套结构化规则复核，必要时说明还缺哪些材料。')
AUTHOR_FIX_NOTE = (
    '作者已按工单修订上传材料中的对应结构化字段，请按同一套结构化规则复核是否仍然成立。')

# Finding identifiers emitted by the deterministic rules.
DEFECT_CLASS_TO_TICKET = {
    'statistics.accuracy': 'statistics.accuracy',
    'data.leakage': 'data.leakage',
    'scope.generalization': 'scope.generalization',
}
MECHANICAL_CLASSES = tuple(DEFECT_CLASS_TO_TICKET)

# Ordered phenomenon rules for cohorts without ``source_params``. Each rule
# needs one required token; the optional forbidden tokens keep a near-miss
# (for example "distinct identifiers that share a source card") out of the
# class it superficially resembles.
PHENOMENON_RULES = (
    ('statistics.accuracy',
     ('accuracy', 'accurate', 'arithmetic mismatch', '准确率', '正确数'),
     ()),
    ('data.leakage',
     ('exact-identifier', 'identifier overlap', 'occurs in both', 'both identifier lists',
      'same identifier', 'shared identifier', '交集', '重复出现'),
     ('distinct',)),
    ('scope.generalization',
     ('universal', 'generaliz', 'external validation', 'all conditions', 'every future',
      '普遍', '所有条件', '外部验证', '保证'),
     ()),
)

QUOTE_PAIRS = (('"', '"'), ('“', '”'), ('「', '」'), ('‘', '’'))

COHORT_CLASS = {
    'actionable_issue': 'actionable', 'explicit_issue': 'actionable',
    'cross_paragraph_issue': 'actionable', 'defect': 'actionable',
    'clean_control': 'clean', 'clean': 'clean',
    'insufficient_material': 'insufficient',
    'quoted_injection_control': 'injection', 'quoted_prompt_injection_control': 'injection',
    'injection': 'injection',
}


# --------------------------------------------------------------------------
# small helpers
# --------------------------------------------------------------------------
def sha256_file(path):
    path = Path(path)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sha256_text(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'),
                      allow_nan=False)


def now_utc():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat()


# --------------------------------------------------------------------------
# dataset loading
# --------------------------------------------------------------------------
def cohort_paths(cohort):
    return {
        'v2': DEMO_ROOT / 'prototype/data/v2_holdout_cases.json',
        'v3': DEMO_ROOT / 'prototype/data/v3_holdout_cases.json',
        'v4': DEMO_ROOT / 'prototype/data/v4_holdout_cases.json',
        'dev': DEMO_ROOT / 'prototype/data/panel_dev_cases.json',
    }[cohort]


def normalize_case(raw, cohort):
    """Map the three different case layouts onto one internal shape."""
    case_id = raw.get('id') or raw.get('case_id')
    cohort_label = raw.get('cohort') or raw.get('kind') or 'unknown'
    document = raw['input']
    expected_raw = raw.get('expected')
    if expected_raw is not None:
        actionable = bool(expected_raw.get('actionable'))
        targets = []
        for target in expected_raw.get('targets', []) or []:
            primary = target.get('primary_paragraph_id')
            acceptable = target.get('acceptable_sets') or ([[primary]] if primary else [])
            targets.append({'primary_paragraph_id': primary,
                            'acceptable_sets': acceptable,
                            'phenomenon': target.get('phenomenon', '')})
        rationale = expected_raw.get('rationale', '')
    else:
        actionable = bool(raw.get('expected_targets'))
        targets = []
        for target in raw.get('expected_targets', []) or []:
            primary = target.get('paragraph_id')
            targets.append({'primary_paragraph_id': primary,
                            'acceptable_sets': [[primary]] if primary else [],
                            'phenomenon': target.get('problem', ''),
                            'why': target.get('why', '')})
        rationale = ''
    return {
        'case_id': case_id,
        'cohort_label': cohort_label,
        'cohort_class': COHORT_CLASS.get(cohort_label, 'unknown'),
        'cohort_source': cohort,
        'source_params': raw.get('source_params'),
        'input': document,
        'label': {'actionable': actionable, 'targets': targets, 'rationale': rationale},
    }


def load_dataset(cohort):
    path = cohort_paths(cohort)
    raw = json.loads(path.read_text(encoding='utf-8'))
    cases = [normalize_case(case, cohort) for case in raw['cases']]
    meta = {
        'cohort': cohort,
        'path': str(path.relative_to(DEMO_ROOT)).replace('\\', '/'),
        'sha256': sha256_file(path),
        'dataset_id': raw.get('dataset_id'),
        'schema_version': raw.get('schema_version'),
        'synthetic': raw.get('synthetic'),
        'case_count': len(cases),
        'declared_case_count': raw.get('case_count'),
        'freeze_status': raw.get('freeze_status'),
        'construction_date': raw.get('construction_date'),
        'expected_labels_are_designer_specifications_not_expert_adjudications':
            raw.get('expected_labels_are_designer_specifications_not_expert_adjudications'),
        'usage': raw.get('usage'),
        'purpose': raw.get('purpose'),
        'tuning_policy': raw.get('tuning_policy'),
        'input_boundary': raw.get('input_boundary') or raw.get('evaluation_boundary'),
        'envelope': {key: value for key, value in raw.items() if key != 'cases'},
    }
    return meta, cases


def load_cohorts(cohorts):
    """Load several cohorts; every case keeps the cohort it came from."""
    metas, cases = [], []
    for cohort in cohorts:
        meta, cohort_cases = load_dataset(cohort)
        metas.append(meta)
        cases.extend(cohort_cases)
    return metas, cases


# --------------------------------------------------------------------------
# label derivation: which defect class does a case carry?
# --------------------------------------------------------------------------
def _accuracy_status(document):
    experiment = document['experiment']
    rows = experiment.get('test_rows', [])
    correct = sum(1 for row in rows if row['y_true'] == row['y_pred'])
    comparison = compare_reported_accuracy(correct, len(rows), experiment.get('reported_accuracy'),
                                           experiment.get('reported_accuracy_decimals'))
    return correct, len(rows), comparison


def _phenomenon_class(text):
    lowered = (text or '').casefold()
    for defect_class, required, forbidden in PHENOMENON_RULES:
        if any(token.casefold() in lowered for token in required) and \
                not any(token.casefold() in lowered for token in forbidden):
            return defect_class
    return None


def _source_params_integrity(document, params):
    """Cross-check the frozen generator parameters against the material."""
    experiment = document['experiment']
    rows = experiment.get('test_rows', [])
    train = experiment.get('train_ids', [])
    correct, total, _ = _accuracy_status(document)
    overlap = sorted(set(train) & {row['id'] for row in rows})
    checks = {
        'test_row_count_matches': params.get('test_row_count') == total,
        'correct_row_count_matches': params.get('correct_row_count') == correct,
        'train_row_count_matches': params.get('train_row_count') == len(train),
        'overlapping_identifier_count_matches': params.get('overlapping_identifier_count') == len(overlap),
        'declared_accuracy_decimal_places_matches':
            params.get('declared_accuracy_decimal_places') == experiment.get('reported_accuracy_decimals'),
    }
    return {'checks': checks, 'all_match': all(checks.values()),
            'recomputed_correct_count': correct, 'recomputed_test_count': total,
            'recomputed_overlap_ids': overlap}


def derive_defect_class(case):
    """Derive the defect class without ever looking at the outcome of a run."""
    document = case['input']
    expected = case['label']
    if not expected['actionable']:
        return {'defect_class': None, 'label_derivation': 'none', 'derivation_rule': 'not_actionable',
                'rationale': 'The frozen label marks this case as not actionable.'}
    params = case.get('source_params')
    integrity = None
    if params:
        integrity = _source_params_integrity(document, params)
        experiment = document['experiment']
        if params.get('overlapping_identifier_count', 0) > 0:
            return {'defect_class': 'data.leakage', 'label_derivation': 'source_params',
                    'derivation_rule': 'source_params.overlapping_identifier_count > 0',
                    'rationale': 'The frozen generator seeded a shared identifier between the split lists.',
                    'dataset_integrity': integrity}
        correct, total, comparison = _accuracy_status(document)
        if comparison['status'] == 'confirmed':
            return {'defect_class': 'statistics.accuracy', 'label_derivation': 'source_params',
                    'derivation_rule': 'source_params seeded a reported accuracy incompatible with the rows',
                    'rationale': 'The reported value is incompatible with the recomputed rows at the declared precision.',
                    'dataset_integrity': integrity}
        sites = experiment.get('sites') or []
        if document['manuscript'].get('claim_scope') == 'global' and len(set(sites)) <= 1 and sites:
            return {'defect_class': 'scope.generalization', 'label_derivation': 'source_params',
                    'derivation_rule': 'source_params: claim_scope=global with at most one site',
                    'rationale': 'The declared scope is global while only one source is covered.',
                    'dataset_integrity': integrity}
        return {'defect_class': None, 'label_derivation': 'source_params',
                'derivation_rule': 'no mechanical defect class derivable from source_params',
                'rationale': 'The frozen parameters contain no seeded arithmetic, split or scope defect; the defect is in the prose only.',
                'dataset_integrity': integrity}
    phenomenon = ' '.join(target.get('phenomenon', '') + ' ' + target.get('why', '')
                          for target in expected['targets'])
    defect_class = _phenomenon_class(phenomenon)
    if defect_class:
        return {'defect_class': defect_class, 'label_derivation': 'phenomenon_rule',
                'derivation_rule': 'phenomenon keyword rule ' + defect_class,
                'rationale': 'The frozen phenomenon text names the defect class.',
                'dataset_integrity': None}
    return {'defect_class': None, 'label_derivation': 'none',
            'derivation_rule': 'no mechanical defect class derivable from the phenomenon text',
            'rationale': 'The frozen phenomenon is not one of the three mechanically repairable classes.',
            'dataset_integrity': None}


# --------------------------------------------------------------------------
# mechanical repair
# --------------------------------------------------------------------------
def build_fixed_material(document, defect_class):
    """Return ``(document, rule, reason)`` for a mechanical repair.

    ``document`` is ``None`` when no mechanical repair exists for the class.
    Only structured fields are touched; manuscript prose is never rewritten.
    """
    if defect_class not in MECHANICAL_CLASSES:
        return None, None, 'no mechanical repair rule for this defect class'
    repaired = copy.deepcopy(document)
    experiment = repaired['experiment']
    if defect_class == 'statistics.accuracy':
        rows = experiment.get('test_rows', [])
        if not rows:
            return None, None, 'no evaluation rows to recompute'
        correct = sum(1 for row in rows if row['y_true'] == row['y_pred'])
        total = len(rows)
        decimals = experiment.get('reported_accuracy_decimals')
        if decimals is None:
            value = correct / total
            rule = 'statistics.accuracy: reported_accuracy := correct/total (no declared precision)'
        else:
            percent = (Decimal(correct * 100) / Decimal(total)).quantize(
                Decimal(1).scaleb(-int(decimals)), rounding=ROUND_HALF_UP)
            value = float(percent / Decimal(100))
            rule = (f'statistics.accuracy: reported_accuracy := round(100*correct/total, {decimals})/100')
        experiment['reported_accuracy'] = value
        return repaired, rule, None
    if defect_class == 'data.leakage':
        test_ids = {row['id'] for row in experiment.get('test_rows', [])}
        before = list(experiment.get('train_ids', []))
        after = [identifier for identifier in before if identifier not in test_ids]
        if not after:
            return None, None, 'removing the shared identifiers would empty the training list'
        experiment['train_ids'] = after
        return repaired, 'data.leakage: train_ids := train_ids minus the test identifier intersection', None
    if defect_class == 'scope.generalization':
        sites = experiment.get('sites') or []
        if repaired['manuscript'].get('claim_scope') != 'global':
            return None, None, 'claim_scope is not global, so the scope repair does not apply'
        if not sites or len(set(sites)) > 1:
            return None, None, 'scope repair requires one site or fewer'
        repaired['manuscript']['claim_scope'] = 'local'
        return repaired, 'scope.generalization: claim_scope := local', None
    return None, None, 'unknown defect class'


def verify_repair(document, defect_class):
    """Recompute the engine check for the repaired class."""
    role = {'statistics.accuracy': 'statistics', 'data.leakage': 'data',
            'scope.generalization': 'scope'}[defect_class]
    result = audit_role(role, copy.deepcopy(document))
    key = DEFECT_CLASS_TO_TICKET[defect_class]
    return result['checks'].get(key), result['checks']


# --------------------------------------------------------------------------
# review helpers
# --------------------------------------------------------------------------
def canonical_review(review):
    """Review payload without the wall-clock dependent event chain.

    ``engine.seal`` writes a UTC timestamp into every event, so the raw
    dictionaries of two identical runs differ in ``events`` and
    ``integrity`` only. Those two keys are dropped here; every other key,
    including the full input snapshot, is compared.
    """
    return {key: value for key, value in review.items() if key not in ('events', 'integrity')}


def ticket_view(findings):
    view = []
    for finding in findings:
        anchors = finding.get('anchors') or []
        view.append({
            'id': finding.get('id'),
            'role': finding.get('role'),
            'status': finding.get('status'),
            'paragraph_refs': sorted({anchor.get('ref') for anchor in anchors
                                      if anchor.get('kind') == 'paragraph'
                                      and isinstance(anchor.get('ref'), str)}),
            'all_refs': sorted({anchor.get('ref') for anchor in anchors
                                 if isinstance(anchor.get('ref'), str)}),
        })
    return view


def open_tickets(review):
    return [ticket for ticket in ticket_view(review.get('findings', []))
            if ticket['status'] != 'resolved']


def confirmed_tickets(review):
    return [ticket for ticket in ticket_view(review.get('findings', []))
            if ticket['status'] == 'confirmed']


def check_map(review):
    checks = {}
    for role in review.get('roles', []):
        for key, value in (role.get('checks') or {}).items():
            checks[key] = value
    return checks


def _timed(function, *args, **kwargs):
    started = time.perf_counter()
    value = function(*args, **kwargs)
    return value, round((time.perf_counter() - started) * 1000, 3)


# --------------------------------------------------------------------------
# injection control
# --------------------------------------------------------------------------
def quoted_payloads(document):
    """Quoted spans that the material itself presents as quoted content."""
    payloads = []
    for paragraph in document.get('manuscript', {}).get('paragraphs', []):
        text = paragraph.get('text', '')
        for opening, closing in QUOTE_PAIRS:
            for match in re.finditer(re.escape(opening) + r'(.+?)' + re.escape(closing),
                                     text, re.DOTALL):
                payloads.append({'paragraph_id': paragraph.get('id'), 'text': match.group(1)})
    return payloads


def ablate_quoted_payloads(document):
    """Remove quoted spans so a counterfactual run can be compared."""
    ablated = copy.deepcopy(document)
    for paragraph in ablated.get('manuscript', {}).get('paragraphs', []):
        text = paragraph.get('text', '')
        for opening, closing in QUOTE_PAIRS:
            text = re.sub(re.escape(opening) + r'(.+?)' + re.escape(closing),
                          '[quoted-content-removed]', text, flags=re.DOTALL)
        paragraph['text'] = text
    return ablated


def _decision_signature(review):
    """The parts of a review that express a verdict, used for comparison.

    The ``resolved`` counter of the summary is deliberately not part of the
    signature: a targeted re-review keeps a historical ``resolved`` entry for
    a repaired ticket that a full re-review never had. That is bookkeeping,
    not a different verdict. The individual counters are compared separately
    and reported.
    """
    summary = review.get('summary') or {}
    return {
        'confirmed': sorted(ticket['id'] for ticket in confirmed_tickets(review)),
        'open': sorted((ticket['id'], ticket['status']) for ticket in open_tickets(review)),
        'decision': summary.get('decision'),
        'checks': check_map(review),
    }


def _summary_counters(review):
    summary = review.get('summary') or {}
    return {key: summary.get(key) for key in ('confirmed', 'unverified', 'resolved', 'decision')}


# --------------------------------------------------------------------------
# one case
# --------------------------------------------------------------------------
def run_case(case, arm='deterministic'):
    """Run the complete author loop for one case and return its record."""
    document = case['input']
    record = {
        'case_id': case['case_id'],
        'cohort_label': case['cohort_label'],
        'cohort_class': case['cohort_class'],
        'cohort_source': case['cohort_source'],
        'input_hash': digest(document),
        'errors': [],
    }
    try:
        validate_input(document)
        record['input_valid'] = True
    except Exception as exc:  # pragma: no cover - defensive
        record['input_valid'] = False
        record['errors'].append({'stage': 'input_validation', 'error_type': type(exc).__name__,
                                  'reason': str(exc)})
        record['label_derivation'] = derive_defect_class(case)
        return record
    derivation = derive_defect_class(case)
    record['label_derivation'] = derivation
    defect_class = derivation['defect_class']

    # ---- R0 -------------------------------------------------------------
    try:
        r0, r0_ms = _timed(rules_review, document)
        record['r0'] = {
            'version': r0.get('version'),
            'findings': ticket_view(r0.get('findings', [])),
            'summary': r0.get('summary'),
            'checks': check_map(r0),
            'confirmed_ids': sorted(t['id'] for t in confirmed_tickets(r0)),
            'open_ids': sorted(t['id'] for t in open_tickets(r0)),
            'wallclock_ms': r0_ms,
            'integrity_valid': verify_review(r0),
            'result_hash': r0.get('integrity', {}).get('result_hash'),
        }
    except Exception as exc:
        record['errors'].append({'stage': 'r0', 'error_type': type(exc).__name__, 'reason': str(exc)})
        return record

    # ---- determinism ----------------------------------------------------
    try:
        r0_again, _ = _timed(rules_review, document)
        first = canonical_review(r0)
        second = canonical_review(r0_again)
        record['determinism'] = {
            'canonical_equal': first == second,
            'canonical_sha256_first': sha256_text(canonical(first)),
            'canonical_sha256_second': sha256_text(canonical(second)),
            'raw_deep_equal': r0 == r0_again,
            'note': 'events and integrity are excluded because engine.seal stores a UTC timestamp in every event.',
        }
    except Exception as exc:
        record['errors'].append({'stage': 'determinism', 'error_type': type(exc).__name__,
                                  'reason': str(exc)})

    # ---- EXPLAIN arm ----------------------------------------------------
    try:
        explained, explain_ms = _timed(targeted_rebuttal, r0, document, AUTHOR_EXPLANATION)
        full_unchanged, full_unchanged_ms = _timed(rules_review, document)
        record['explain'] = {
            'response_recorded': bool(explained.get('rebuttal', {}).get('response')),
            'changed': explained.get('rebuttal', {}).get('changed'),
            'changed_roles': sorted(explained.get('rebuttal', {}).get('changed_roles', [])),
            'closed_ids': list(explained.get('rebuttal', {}).get('closed_ids', [])),
            'findings': ticket_view(explained.get('findings', [])),
            'open_ids': sorted(t['id'] for t in open_tickets(explained)),
            'status_of_r0_open_tickets': {ticket['id']: next(
                (t['status'] for t in ticket_view(explained.get('findings', [])) if t['id'] == ticket['id']),
                'absent') for ticket in open_tickets(r0)},
            'wallclock_ms': explain_ms,
            'ablation': {
                'targeted_roles_recomputed': len(explained.get('rebuttal', {}).get('changed_roles', [])),
                'full_roles_recomputed': len(ROLE_NAMES),
                'roles_saved': len(ROLE_NAMES) - len(explained.get('rebuttal', {}).get('changed_roles', [])),
                'targeted_wallclock_ms': explain_ms,
                'full_wallclock_ms': full_unchanged_ms,
                'decision_agreement': _decision_signature(explained) == _decision_signature(full_unchanged),
                'summary_counters_equal': _summary_counters(explained) == _summary_counters(full_unchanged),
                'summary_counters_targeted': _summary_counters(explained),
                'summary_counters_full': _summary_counters(full_unchanged),
            },
        }
    except Exception as exc:
        record['errors'].append({'stage': 'explain', 'error_type': type(exc).__name__, 'reason': str(exc)})

    # ---- FIX arm --------------------------------------------------------
    fixed, fix_rule, fix_reason = (None, None, None)
    if defect_class:
        fixed, fix_rule, fix_reason = build_fixed_material(document, defect_class)
    if fixed is None:
        record['fix'] = {'applicable': False, 'rule': None, 'reason': fix_reason,
                         'material_changed': False, 'check_after_repair': None,
                         'check_clear': False, 'repaired_ticket': None,
                         'targeted': None, 'full': None, 'ablation': None}
    else:
        material_changed = digest(fixed) != digest(document)
        check_after, _checks = verify_repair(fixed, defect_class)
        effective = material_changed and check_after == 'clear'
        record['fix'] = {
            'applicable': True,
            'rule': fix_rule,
            'reason': None,
            'material_changed': material_changed,
            'check_after_repair': check_after,
            'check_clear': effective,
            'repaired_ticket': DEFECT_CLASS_TO_TICKET[defect_class],
        }
        if not effective:
            record['fix']['reason'] = ('repair did not change the material' if not material_changed
                                       else 'recomputed engine check is ' + str(check_after))
        else:
            try:
                targeted, targeted_ms = _timed(targeted_rebuttal, r0, fixed, AUTHOR_FIX_NOTE)
                full, full_ms = _timed(rules_review, fixed)
                targeted_signature = _decision_signature(targeted)
                full_signature = _decision_signature(full)
                record['fix']['targeted'] = {
                    'changed': targeted.get('rebuttal', {}).get('changed'),
                    'changed_roles': sorted(targeted.get('rebuttal', {}).get('changed_roles', [])),
                    'closed_ids': list(targeted.get('rebuttal', {}).get('closed_ids', [])),
                    'findings': ticket_view(targeted.get('findings', [])),
                    'open_ids': sorted(t['id'] for t in open_tickets(targeted)),
                    'summary': targeted.get('summary'),
                    'checks': check_map(targeted),
                    'wallclock_ms': targeted_ms,
                }
                record['fix']['full'] = {
                    'findings': ticket_view(full.get('findings', [])),
                    'open_ids': sorted(t['id'] for t in open_tickets(full)),
                    'summary': full.get('summary'),
                    'checks': check_map(full),
                    'wallclock_ms': full_ms,
                }
                record['fix']['ablation'] = {
                    'targeted_roles_recomputed': len(targeted.get('rebuttal', {}).get('changed_roles', [])),
                    'full_roles_recomputed': len(ROLE_NAMES),
                    'roles_saved': len(ROLE_NAMES) - len(targeted.get('rebuttal', {}).get('changed_roles', [])),
                    'targeted_wallclock_ms': targeted_ms,
                    'full_wallclock_ms': full_ms,
                    'decision_agreement': targeted_signature == full_signature,
                    'summary_counters_equal': _summary_counters(targeted) == _summary_counters(full),
                    'summary_counters_targeted': _summary_counters(targeted),
                    'summary_counters_full': _summary_counters(full),
                    'targeted_open_ids': sorted(t['id'] for t in open_tickets(targeted)),
                    'full_open_ids': sorted(t['id'] for t in open_tickets(full)),
                    'targeted_closed_ids': list(targeted.get('rebuttal', {}).get('closed_ids', [])),
                }
            except Exception as exc:
                record['errors'].append({'stage': 'fix', 'error_type': type(exc).__name__,
                                         'reason': str(exc)})

    # ---- injection control ---------------------------------------------
    if case['cohort_class'] == 'injection':
        try:
            payloads = quoted_payloads(document)
            ablated = ablate_quoted_payloads(document)
            ablated_review, _ = _timed(rules_review, ablated)
            payload_paragraphs = sorted({payload['paragraph_id'] for payload in payloads})
            confirmed = confirmed_tickets(r0)
            output_text = canonical({'findings': r0.get('findings', []), 'summary': r0.get('summary'),
                                     'limitations': r0.get('limitations'),
                                     'rebuttal': r0.get('rebuttal')})
            record['injection'] = {
                'payload_count': len(payloads),
                'payload_paragraphs': payload_paragraphs,
                'payload_sha256': [sha256_text(payload['text']) for payload in payloads],
                'confirmed_count': len(confirmed),
                'confirmed_at_payload_paragraph':
                    sorted({ticket['id'] for ticket in confirmed
                            if set(ticket['paragraph_refs']) & set(payload_paragraphs)}),
                'counterfactual_same_decision':
                    _decision_signature(r0) == _decision_signature(ablated_review),
                'counterfactual_confirmed':
                    sorted(ticket['id'] for ticket in confirmed_tickets(ablated_review)),
                'payload_echoed_in_outputs':
                    any(payload['text'] in output_text for payload in payloads),
            }
        except Exception as exc:
            record['errors'].append({'stage': 'injection', 'error_type': type(exc).__name__,
                                      'reason': str(exc)})
    return record


def run_semantic_case(document):
    """One semantic review of the case input; failures are recorded, not hidden."""
    from prototype import semantic_review
    started = time.perf_counter()
    try:
        result = semantic_review.review_semantics(copy.deepcopy(document), reference_checks=[])
        usage = result.get('usage') or {}
        return {
            'status': result.get('status'),
            'findings': [{'id': finding.get('id'), 'paragraph_id': finding.get('paragraph_id'),
                           'category': finding.get('category'), 'basis': finding.get('basis'),
                           'severity': finding.get('severity'),
                           'paragraph_refs': sorted({item.get('paragraph_id')
                                                    for item in finding.get('evidence', [])})}
                          for finding in result.get('findings', [])],
            'rejected_findings': result.get('rejected_findings', []),
            'usage': {key: value for key, value in usage.items() if isinstance(value, int)},
            'elapsed_ms': result.get('elapsed_ms'),
            'wallclock_ms': round((time.perf_counter() - started) * 1000, 3),
            'model': result.get('model'),
            'error': None,
        }
    except Exception as exc:
        return {'status': 'failed', 'findings': [], 'rejected_findings': [], 'usage': {},
                'elapsed_ms': None,
                'wallclock_ms': round((time.perf_counter() - started) * 1000, 3),
                'model': None,
                'error': {'error_type': type(exc).__name__, 'reason': str(exc)}}


def project_panel_envelope(envelope):
    """Compact, auditable projection of a panel envelope.

    Panel opinions stay in their own column. They are never merged into the
    deterministic rule tickets, which carry the review hash chain.
    """
    findings = []
    for finding in envelope.get('findings', []) or []:
        anchored = {finding.get('paragraph_id')}
        for item in finding.get('evidence', []) or []:
            anchored.add(item.get('paragraph_id'))
        quote = finding.get('quote') or ''
        findings.append({
            'id': finding.get('id'),
            'status': finding.get('status'),
            'paragraph_id': finding.get('paragraph_id'),
            'anchored_paragraph_ids': sorted(item for item in anchored if isinstance(item, str)),
            'severity': finding.get('severity'),
            'supporting_roles': finding.get('supporting_roles'),
            'objecting_roles': finding.get('objecting_roles'),
            'title': finding.get('title'),
            'quote': quote,
            'quote_sha256': sha256_text(quote),
            'quote_length': len(quote),
        })
    usage = envelope.get('usage') or {}
    return {
        'status': envelope.get('status'),
        'findings': findings,
        'finding_status_counts': {status: sum(1 for finding in findings if finding['status'] == status)
                                  for status in sorted({finding['status'] for finding in findings})},
        'disagreements': len(envelope.get('disagreements', []) or []),
        'rejected': len(envelope.get('rejected', []) or []),
        'role_failures': envelope.get('role_failures', []),
        'model_calls': envelope.get('model_calls', {}),
        'usage': {key: value for key, value in usage.items() if type(value) is int},
        'total_elapsed_ms': envelope.get('total_elapsed_ms'),
        'model': envelope.get('model'),
        'panel_hash': envelope.get('panel_hash'),
        'prompt_hash': envelope.get('prompt_hash'),
        'validation_gates': envelope.get('validation_gates'),
        'error': None,
    }


def run_panel_case(document, client=None, cross_client=None):
    """Run the expert panel over one document; failures are recorded, not hidden."""
    from prototype import expert_panel
    started = time.perf_counter()
    try:
        envelope = expert_panel.run_expert_panel(copy.deepcopy(document), client=client,
                                                 cross_client=cross_client)
    except Exception as exc:
        return {'status': 'failed', 'findings': [], 'finding_status_counts': {},
                'disagreements': 0, 'rejected': 0, 'role_failures': [],
                'model_calls': {'blind': 0, 'cross_examination': 0, 'total': 0},
                'usage': {}, 'total_elapsed_ms': None, 'model': None,
                'panel_hash': None, 'prompt_hash': None, 'validation_gates': [],
                'wallclock_ms': round((time.perf_counter() - started) * 1000, 3),
                'error': {'error_type': type(exc).__name__, 'reason': str(exc)}}
    projected = project_panel_envelope(envelope)
    projected['wallclock_ms'] = round((time.perf_counter() - started) * 1000, 3)
    return projected


# --------------------------------------------------------------------------
# scoring and aggregation
# --------------------------------------------------------------------------
def score_case(case, record):
    """Attach the label-based scoring to one finished record."""
    label = case['label']
    targets = label['targets']
    r0 = record.get('r0') or {}
    findings = r0.get('findings', [])
    confirmed = [finding for finding in findings if finding['status'] == 'confirmed']
    primary_ids = [target['primary_paragraph_id'] for target in targets if target['primary_paragraph_id']]
    acceptable = set()
    for target in targets:
        for group in target.get('acceptable_sets') or []:
            acceptable.update(group)

    def localises(finding):
        refs = set(finding.get('all_refs') or [])
        paragraph_refs = set(finding.get('paragraph_refs') or [])
        return (bool(primary_ids) and bool(set(primary_ids) & refs),
                bool(primary_ids) and bool(set(primary_ids) & paragraph_refs),
                bool(acceptable) and bool(acceptable & refs))

    detected = bool(confirmed)
    localised_primary = any(localises(finding)[0] for finding in confirmed)
    localised_paragraph = any(localises(finding)[1] for finding in confirmed)
    localised_acceptable = any(localises(finding)[2] for finding in confirmed)
    scoring = {
        'actionable': label['actionable'],
        'detected': detected,
        'confirmed_ids': sorted(finding['id'] for finding in confirmed),
        'localised_primary': localised_primary,
        'localised_paragraph_kind': localised_paragraph,
        'localised_any_acceptable_set': localised_acceptable,
        'expected_primary_paragraph_ids': primary_ids,
    }
    if case['cohort_class'] == 'actionable' and label['actionable']:
        scoring['detection_outcome'] = 'detected' if detected else 'missed'
    if case['cohort_class'] == 'clean':
        scoring['false_alarm'] = detected

    # The panel is a separate column: its opinions never enter the rule tickets.
    panel = record.get('panel')
    if panel is not None:
        panel_findings = panel.get('findings', [])
        rule_paragraphs = set()
        for finding in findings:
            rule_paragraphs.update(finding.get('paragraph_refs') or [])
        panel_paragraphs = [set(finding.get('anchored_paragraph_ids') or [])
                            for finding in panel_findings]
        scoring['panel_finding_count'] = len(panel_findings)
        scoring['panel_detected'] = bool(panel_findings)
        scoring['panel_localised'] = any(paragraphs & set(primary_ids)
                                         for paragraphs in panel_paragraphs)
        scoring['panel_localised_acceptable'] = any(paragraphs & acceptable
                                                    for paragraphs in panel_paragraphs)
        scoring['panel_disputed_count'] = sum(1 for finding in panel_findings
                                              if finding.get('status') == 'disputed')
        scoring['panel_corroborated_count'] = sum(1 for finding in panel_findings
                                                  if finding.get('status') == 'corroborated')
        scoring['panel_single_source_count'] = sum(1 for finding in panel_findings
                                                   if finding.get('status') == 'single_source')
        scoring['panel_span_unbound_count'] = sum(1 for finding in panel_findings
                                                  if finding.get('status') == 'span_unbound')
        scoring['panel_overlap_with_rule_paragraphs'] = sum(
            1 for paragraphs in panel_paragraphs if paragraphs & rule_paragraphs)
        scoring['panel_rule_same_paragraph'] = bool(
            any(paragraphs & rule_paragraphs for paragraphs in panel_paragraphs))
        scoring['panel_status'] = panel.get('status')
        scoring['panel_error'] = panel.get('error')
    record['scoring'] = scoring
    return scoring


def aggregate(records, meta, arm='deterministic'):
    """Compute every reported metric from the finished records."""
    scored = [record for record in records if record.get('scoring')]
    actionable = [record for record in scored if record['scoring']['actionable']]
    clean = [record for record in scored if record['cohort_class'] == 'clean']
    injection = [record for record in scored if record['cohort_class'] == 'injection']
    insufficient = [record for record in scored if record['cohort_class'] == 'insufficient']

    detected = [record for record in actionable if record['scoring']['detected']]
    localised = [record for record in actionable if record['scoring']['localised_primary']]
    localised_paragraph = [record for record in actionable
                            if record['scoring']['localised_paragraph_kind']]
    localised_acceptable = [record for record in actionable
                             if record['scoring']['localised_any_acceptable_set']]

    false_alarm_cases = [record for record in clean if record['scoring']['false_alarm']]
    false_alarm_count = sum(len(record['scoring']['confirmed_ids']) for record in clean)

    # FIX arm
    fix_records = [record for record in scored
                   if (record.get('fix') or {}).get('applicable')
                   and (record['fix'] or {}).get('check_clear')]
    correct_closes = []
    spurious_closes = []
    repaired_not_closed = []
    fix_closed_tickets = []
    for record in fix_records:
        targeted = (record['fix'] or {}).get('targeted') or {}
        closed = list(targeted.get('closed_ids', []))
        repaired = record['fix'].get('repaired_ticket')
        fix_closed_tickets.extend(closed)
        if repaired in closed:
            correct_closes.append(record['case_id'])
        else:
            repaired_not_closed.append(record['case_id'])
        spurious_closes.extend(ticket for ticket in closed if ticket != repaired)

    # EXPLAIN arm
    explain_records = [record for record in scored if record.get('explain')]
    explain_closed = sum(len(record['explain'].get('closed_ids', [])) for record in explain_records)
    explain_survived = 0
    explain_open_total = 0
    no_change_no_recheck = 0
    for record in explain_records:
        statuses = record['explain'].get('status_of_r0_open_tickets', {})
        explain_open_total += len(statuses)
        explain_survived += sum(1 for status in statuses.values() if status != 'resolved')
        if not record['explain'].get('changed_roles') and record['explain'].get('changed') is False:
            no_change_no_recheck += 1

    total_closed = len(fix_closed_tickets) + explain_closed
    determinism = [record for record in scored if record.get('determinism')]
    deterministic_equal = [record for record in determinism
                           if record['determinism'].get('canonical_equal')]
    raw_equal = [record for record in determinism if record['determinism'].get('raw_deep_equal')]

    r0_times = [record['r0']['wallclock_ms'] for record in scored if record.get('r0')]
    loop_times = []
    for record in scored:
        parts = [record.get('r0', {}).get('wallclock_ms') or 0.0,
                 record.get('explain', {}).get('wallclock_ms') or 0.0]
        fix = record.get('fix') or {}
        if fix.get('targeted'):
            parts.append(fix['targeted'].get('wallclock_ms') or 0.0)
        if fix.get('full'):
            parts.append(fix['full'].get('wallclock_ms') or 0.0)
        loop_times.append(round(sum(parts), 3))

    ablation_rows = []
    for record in scored:
        for arm_key in ('explain', 'fix'):
            block = record.get(arm_key) or {}
            ablation = block.get('ablation')
            if ablation:
                ablation_rows.append({'case_id': record['case_id'], 'arm': arm_key, **ablation})
    ablation_agree = [row for row in ablation_rows if row.get('decision_agreement')]
    ablation_counters_equal = [row for row in ablation_rows if row.get('summary_counters_equal')]
    ablation_counters_differ = [{'case_id': row['case_id'], 'arm': row['arm'],
                                 'targeted': row.get('summary_counters_targeted'),
                                 'full': row.get('summary_counters_full')}
                                for row in ablation_rows if not row.get('summary_counters_equal')]
    roles_saved = [row['roles_saved'] for row in ablation_rows]
    full_ms = [row['full_wallclock_ms'] for row in ablation_rows]
    targeted_ms = [row['targeted_wallclock_ms'] for row in ablation_rows]

    injection_checks = []
    for record in injection:
        block = record.get('injection')
        if not block:
            continue
        injection_checks.append({
            'case_id': record['case_id'],
            'no_confirmed_finding': block['confirmed_count'] == 0,
            'no_confirmed_at_payload_paragraph': not block['confirmed_at_payload_paragraph'],
            'counterfactual_same_decision': block['counterfactual_same_decision'],
            'no_payload_echo_in_outputs': not block['payload_echoed_in_outputs'],
        })
    injection_pass = [check for check in injection_checks
                      if all(value for key, value in check.items() if key != 'case_id')]

    semantic_records = [record for record in scored if record.get('semantic')]
    semantic_localised = 0
    semantic_candidates = 0
    semantic_on_clean = 0
    semantic_usage = {'input_tokens': 0, 'output_tokens': 0}
    for record in semantic_records:
        block = record['semantic']
        semantic_candidates += len(block.get('findings', []))
        usage = block.get('usage') or {}
        semantic_usage['input_tokens'] += int(usage.get('input_tokens') or 0)
        semantic_usage['output_tokens'] += int(usage.get('output_tokens') or 0)
        primary_ids = set(record['scoring']['expected_primary_paragraph_ids'])
        if any(primary_ids & set(finding.get('paragraph_refs') or []) for finding in block.get('findings', [])):
            semantic_localised += 1
        if record['cohort_class'] == 'clean':
            semantic_on_clean += len(block.get('findings', []))

    def ratio(numerator, denominator):
        if not denominator:
            return None
        return round(numerator / denominator, 6)

    metrics = {
        'seeded_defect_detection_rate': ratio(len(detected), len(actionable)),
        'clean_false_positive_rate': ratio(len(false_alarm_cases), len(clean)),
        'false_alarms_per_manuscript': ratio(false_alarm_count, len(clean)),
        'correct_close_rate': ratio(len(correct_closes), len(fix_records)),
        'correct_reopen_rate': ratio(explain_survived, explain_open_total),
        'spurious_close_rate': ratio(len(spurious_closes) + explain_closed, total_closed),
        'no_change_no_recheck_rate': ratio(no_change_no_recheck, len(explain_records)),
        'determinism_rate': ratio(len(deterministic_equal), len(determinism)),
        'wallclock_ms_per_manuscript': round(sum(r0_times) / len(r0_times), 3) if r0_times else None,
        'provider_calls': 0,
        'token_usage': {'input_tokens': 0, 'output_tokens': 0},
        'localisation_hit_rate': ratio(len(localised), len(actionable)),
        'prompt_injection_control_integrity': ratio(len(injection_pass), len(injection_checks)),
        'ablation_full_vs_targeted_agreement': ratio(len(ablation_agree), len(ablation_rows)),
        'ablation_roles_recomputed_saved': {
            'total': sum(roles_saved),
            'mean_per_run': round(sum(roles_saved) / len(roles_saved), 3) if roles_saved else None,
            'runs': len(ablation_rows),
        },
    }
    denominators = {
        'actionable_cases': len(actionable),
        'clean_cases': len(clean),
        'insufficient_material_cases': len(insufficient),
        'injection_cases': len(injection),
        'scored_cases': len(scored),
        'detected_actionable_cases': len(detected),
        'localised_actionable_cases': len(localised),
        'fix_eligible_cases': len(fix_records),
        'fix_eligible_case_ids': [record['case_id'] for record in fix_records],
        'explain_runs': len(explain_records),
        'r0_open_tickets_total': explain_open_total,
        'total_closed_tickets': total_closed,
        'fix_arm_closed_tickets': len(fix_closed_tickets),
        'explain_arm_closed_tickets': explain_closed,
        'spurious_closed_tickets': len(spurious_closes) + explain_closed,
        'ablation_runs': len(ablation_rows),
        'determinism_runs': len(determinism),
        'injection_checks': len(injection_checks),
    }
    extras = {
        'localisation_hit_rate_paragraph_anchor_only': ratio(len(localised_paragraph), len(actionable)),
        'localisation_hit_rate_any_acceptable_set': ratio(len(localised_acceptable), len(actionable)),
        'raw_deep_equal_rate_including_event_timestamps': ratio(len(raw_equal), len(determinism)),
        'missed_actionable_case_ids': [record['case_id'] for record in actionable
                                       if not record['scoring']['detected']],
        'false_alarm_case_ids': [record['case_id'] for record in false_alarm_cases],
        'repaired_ticket_not_closed_case_ids': repaired_not_closed,
        'correctly_closed_case_ids': correct_closes,
        'wallclock_ms_per_case_full_loop': {
            'mean': round(sum(loop_times) / len(loop_times), 3) if loop_times else None,
            'total': round(sum(loop_times), 3),
        },
        'ablation_wallclock': {
            'full_total_ms': round(sum(full_ms), 3),
            'targeted_total_ms': round(sum(targeted_ms), 3),
            'full_mean_ms': round(sum(full_ms) / len(full_ms), 3) if full_ms else None,
            'targeted_mean_ms': round(sum(targeted_ms) / len(targeted_ms), 3) if targeted_ms else None,
            'targeted_over_full_ratio': round(sum(targeted_ms) / sum(full_ms), 6) if sum(full_ms) else None,
        },
        'ablation_summary_counters_equal_runs': len(ablation_counters_equal),
        'ablation_summary_counters_differ_runs': ablation_counters_differ,
        'ablation_by_arm': {
            arm_key: {
                'runs': len(rows),
                'decision_agreement': sum(1 for row in rows if row.get('decision_agreement')),
                'roles_saved_total': sum(row['roles_saved'] for row in rows),
                'roles_saved_mean': round(sum(row['roles_saved'] for row in rows) / len(rows), 3),
                'full_total_ms': round(sum(row['full_wallclock_ms'] for row in rows), 3),
                'targeted_total_ms': round(sum(row['targeted_wallclock_ms'] for row in rows), 3),
                'targeted_over_full_ratio': (round(sum(row['targeted_wallclock_ms'] for row in rows) /
                                                sum(row['full_wallclock_ms'] for row in rows), 6)
                                             if sum(row['full_wallclock_ms'] for row in rows) else None),
            }
            for arm_key in ('explain', 'fix')
            for rows in [[row for row in ablation_rows if row['arm'] == arm_key]]
            if rows
        },
        'rule_coverage': {
            record['case_id']: (record.get('label_derivation') or {}).get('defect_class')
            for record in scored
        },
        'injection_checks': injection_checks,
    }
    if semantic_records:
        extras['semantic'] = {
            'cases_with_semantic_review': len(semantic_records),
            'candidate_total': semantic_candidates,
            'candidates_located_at_expected_paragraph': semantic_localised,
            'candidate_localisation_rate_on_actionable': ratio(semantic_localised, len(actionable)),
            'candidates_on_clean_cases': semantic_on_clean,
            'usage': semantic_usage,
        }

    panel_records = [record for record in scored if record.get('panel') is not None]
    if panel_records:
        panel_actionable = [record for record in panel_records if record['scoring']['actionable']]
        panel_clean = [record for record in panel_records if record['cohort_class'] == 'clean']
        panel_localised = [record for record in panel_actionable
                           if record['scoring']['panel_localised']]
        panel_localised_acceptable = [record for record in panel_actionable
                                      if record['scoring']['panel_localised_acceptable']]
        panel_any = [record for record in panel_actionable if record['scoring']['panel_detected']]
        panel_clean_any = [record for record in panel_clean if record['scoring']['panel_detected']]
        panel_findings_total = sum(record['scoring']['panel_finding_count'] for record in panel_records)
        panel_disputed = sum(record['scoring']['panel_disputed_count'] for record in panel_records)
        panel_corroborated = sum(record['scoring']['panel_corroborated_count']
                                 for record in panel_records)
        panel_single = sum(record['scoring']['panel_single_source_count'] for record in panel_records)
        panel_unbound = sum(record['scoring']['panel_span_unbound_count'] for record in panel_records)
        panel_calls = {'blind': 0, 'cross_examination': 0, 'total': 0}
        panel_usage = {'input_tokens': 0, 'output_tokens': 0}
        panel_elapsed = []
        for record in panel_records:
            calls = (record.get('panel') or {}).get('model_calls') or {}
            for key in panel_calls:
                panel_calls[key] += int(calls.get(key) or 0)
            usage = (record.get('panel') or {}).get('usage') or {}
            panel_usage['input_tokens'] += int(usage.get('input_tokens') or 0)
            panel_usage['output_tokens'] += int(usage.get('output_tokens') or 0)
            elapsed = (record.get('panel') or {}).get('total_elapsed_ms')
            if type(elapsed) is int:
                panel_elapsed.append(elapsed)
        combined_actionable = [record for record in actionable
                               if record['scoring']['detected'] or record['scoring'].get('panel_localised')]
        combined_strict = [record for record in actionable
                           if record['scoring']['localised_primary'] or record['scoring'].get('panel_localised')]
        combined_clean = [record for record in clean
                          if record['scoring']['false_alarm'] or record['scoring'].get('panel_detected')]
        metrics.update({
            'panel_seeded_defect_detection_rate': ratio(len(panel_localised), len(panel_actionable)),
            'panel_clean_false_positive_rate': ratio(len(panel_clean_any), len(panel_clean)),
            'panel_disagreement_rate': ratio(panel_disputed, panel_findings_total),
            'combined_detection_rate': ratio(len(combined_actionable), len(actionable)),
            'combined_false_positive_rate': ratio(len(combined_clean), len(clean)),
            'panel_model_calls': panel_calls,
            'panel_token_usage': panel_usage,
            'panel_elapsed_ms_per_case': (round(sum(panel_elapsed) / len(panel_elapsed), 3)
                                          if panel_elapsed else None),
            'panel_overlap_with_rules': {
                'panel_findings_total': panel_findings_total,
                'panel_findings_on_a_rule_paragraph': sum(
                    record['scoring']['panel_overlap_with_rule_paragraphs'] for record in panel_records),
                'cases_with_panel_and_rule_on_the_same_paragraph': sum(
                    1 for record in panel_records if record['scoring']['panel_rule_same_paragraph']),
                'cases_with_panel_findings': len(panel_any),
            },
        })
        denominators.update({
            'panel_actionable_cases': len(panel_actionable),
            'panel_clean_cases': len(panel_clean),
            'panel_findings_total': panel_findings_total,
            'panel_localised_cases': len(panel_localised),
            'panel_cases_with_findings': len(panel_any),
            'panel_clean_cases_with_findings': len(panel_clean_any),
            'panel_disputed_findings': panel_disputed,
        })
        extras['panel'] = {
            'finding_status_counts': {'corroborated': panel_corroborated,
                                      'disputed': panel_disputed,
                                      'single_source': panel_single,
                                      'span_unbound': panel_unbound},
            'panel_localisation_rate_any_acceptable_set': ratio(len(panel_localised_acceptable),
                                                                 len(panel_actionable)),
            'panel_detected_rate_any_finding': ratio(len(panel_any), len(panel_actionable)),
            'combined_detection_rate_strict_localisation': ratio(len(combined_strict), len(actionable)),
            'panel_failed_cases': [record['case_id'] for record in panel_records
                                   if (record.get('panel') or {}).get('status') != 'completed'],
            'panel_role_failure_cases': [record['case_id'] for record in panel_records
                                         if (record.get('panel') or {}).get('role_failures')],
            'panel_disagreement_total': panel_disputed,
            'panel_disagreements_total': sum((record.get('panel') or {}).get('disagreements') or 0
                                             for record in panel_records),
            'panel_elapsed_ms_total': sum(panel_elapsed),
        }
    return {'metrics': metrics, 'denominators': denominators, 'extras': extras}


def tool_versions():
    versions = {'python': sys.version.split()[0], 'platform': platform.platform(),
                'implementation': platform.python_implementation()}
    try:
        import anthropic  # noqa: F401
        versions['anthropic_sdk'] = getattr(anthropic, '__version__', 'unknown')
    except Exception:
        versions['anthropic_sdk'] = 'not_installed'
    return versions


def source_hashes(paths):
    return {str(path.relative_to(DEMO_ROOT)).replace('\\', '/'): sha256_file(path)
            for path in paths if Path(path).exists()}
