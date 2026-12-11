"""Replay frozen revision contracts offline, preserving every attempt.

This checks deterministic evidence continuity, not reviewer or model accuracy.
No external service, credential, old-version directory, or model is needed.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import socket
import sys
from collections import Counter
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT))

from prototype.engine import digest, review
from prototype.revision import compute_revision
from prototype.session_store import SessionStore

FROZEN_SHA256 = 'f1c80848a8017788a7799b83546b560693cdfd7cbc28d572de8b24753387a114'
DEPENDENCY_KEYS = {'document': 'input', 'experiment': 'experiment', 'references': 'references',
                   'reference_checks': 'reference_checks', 'provenance': 'provenance', 'scope': 'review_scope'}
FORBIDDEN_STATUSES = {'closed', 'resolved', 'verified', 'fixed', 'resolved_automatically'}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def normalize_evidence(item):
    """Map report fields to the already frozen, neutral fixture vocabulary.

    Stable ID and page determine location here; array index relocation remains
    visible in the raw report but is not a different evidence identity.
    """
    count = item['match_count']
    if count == 0:
        return {'location': 'absent', 'context': 'not_available', 'quote_occurrences': 0}
    if count > 1:
        return {'location': 'ambiguous', 'context': 'not_available', 'quote_occurrences': count}
    old, current = item['original'], item['matches'][0]
    return {'location': ('same' if (old['paragraph_id'], old.get('page')) ==
                         (current['paragraph_id'], current.get('page')) else 'relocated'),
            'context': 'same' if old['content_hash'] == current['content_hash'] else 'changed',
            'quote_occurrences': count}


def raw_status_consistent(item):
    count = item['match_count']
    if count == 0:
        expected = 'missing'
    elif count > 1:
        expected = 'ambiguous'
    else:
        old, current = item['original'], item['matches'][0]
        if old['content_hash'] != current['content_hash']:
            expected = 'context_changed'
        elif any(old.get(key) != current.get(key) for key in ('paragraph_id', 'paragraph_index', 'page')):
            expected = 'relocated'
        else:
            expected = 'unchanged'
    return item['status'] == expected


def family(ident):
    number = int(ident[1:])
    if number <= 6: return 'known_record_evidence'
    if number <= 11: return 'nontext_dependencies'
    if number <= 20: return 'synthetic_multi_evidence'
    if number == 21: return 'scope_coverage'
    return 'invalid_input_rejection'


def compare_case(case, baselines):
    baseline = copy.deepcopy(baselines[case['baseline']])
    material = copy.deepcopy(case['current_material'])
    original_baseline_hash, original_material_hash = digest(baseline), digest(material)
    expected = case['expected']
    record = {'id': case['id'], 'title': case['title'], 'family': family(case['id']),
              'baseline': case['baseline'], 'expected': expected, 'checks': {}}
    stage = 'current_material_validation'
    try:
        current = SessionStore.validate_payload(dict(review=review(material['input']),
            semantic=None, reference_checks=material['reference_checks'], triage=[], provenance=material['provenance']))
        if case['invalid_mutation'] == 'baseline_review_input_hash':
            baseline['review']['input_hash'] = '0' * 64
        call_baseline_hash, call_current_hash = digest(baseline), digest(current)
        stage = 'revision_computation'
        report = compute_revision(baseline, current)
        record['checks']['accepted_as_expected'] = expected['acceptance'] == 'valid'
        record['checks']['arguments_immutable'] = (digest(baseline) == call_baseline_hash and
                                                  digest(current) == call_current_hash)
        auto_closed = sum(item.get('status') in FORBIDDEN_STATUSES or
                          item.get('auto_closed') is True or item.get('resolved') is True
                          for item in report['items'])
        record['auto_closed_count'] = auto_closed
        record['checks']['zero_auto_closed'] = auto_closed == 0
        record['checks']['deterministic_replay'] = compute_revision(baseline, current) == report
        record['checks']['report_hash_valid'] = report['report_hash'] == digest({
            key: value for key, value in report.items() if key != 'report_hash'})
        if expected['acceptance'] == 'valid':
            item = report['items'][0]
            actual = {'acceptance': 'valid', 'auto_closed': bool(auto_closed),
                      'evidence': [normalize_evidence(e) for e in item['evidence']],
                      'dependencies': {key: report['dependencies_changed'][raw]
                                       for key, raw in DEPENDENCY_KEYS.items()},
                      'recheck_required': item['requires_recheck']}
            for key in expected:
                record['checks']['expected_' + key] = actual[key] == expected[key]
            record['checks']['one_old_candidate_preserved'] = len(report['items']) == 1
            record['checks']['all_evidence_preserved'] = len(item['evidence']) == len(expected['evidence'])
            record['checks']['raw_status_semantics'] = all(raw_status_consistent(e) for e in item['evidence'])
            record['checks']['old_author_decisions_preserved'] = item['prior_decisions'] == baseline['triage']
            record['checks']['no_current_semantic_or_decisions_created'] = current['semantic'] is None and current['triage'] == []
            if case['id'] == 'R21':
                record['checks']['omitted_pages_stay_unknown'] = report['scope']['omitted_pages_remain_unknown'] is True
            record['actual'] = actual
        else:
            record['actual'] = {'acceptance': 'valid', 'unexpected_report_hash': report['report_hash']}
        record['report'] = report
    except ValueError as exc:
        record['actual'] = {'acceptance': 'reject', 'stage': stage, 'reason': str(exc)}
        record['checks']['rejected_as_expected'] = expected['acceptance'] == 'reject'
        record['auto_closed_count'] = 0
    except Exception as exc:
        # There is no provider exception path; only local fixture diagnostics.
        record['actual'] = {'acceptance': 'unexpected_error', 'stage': stage,
                            'error_type': type(exc).__name__, 'reason': str(exc)}
        record['checks']['no_unexpected_error'] = False
        record['auto_closed_count'] = 0
    record['checks']['frozen_material_not_mutated'] = digest(material) == original_material_hash
    if case['invalid_mutation'] != 'baseline_review_input_hash':
        record['checks']['baseline_not_mutated'] = digest(baseline) == original_baseline_hash
    record['passed'] = all(record['checks'].values())
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / 'evidence/revision_benchmark_validation.json')
    args = parser.parse_args()
    case_path = ROOT / 'prototype/data/revision_cases.json'
    actual_sha = sha(case_path)
    if actual_sha != FROZEN_SHA256:
        raise SystemExit('Frozen revision dataset hash mismatch; refusing evaluation.')
    cases = json.loads(case_path.read_text(encoding='utf-8'))
    started = datetime.now(timezone.utc)
    calls = Counter()
    def forbidden(kind):
        def fail(*_args, **_kwargs):
            calls[kind] += 1
            raise AssertionError('Offline revision benchmark forbids ' + kind)
        return fail
    with ExitStack() as stack:
        stack.enter_context(patch.object(socket.socket, 'connect', side_effect=forbidden('network')))
        for target in ('prototype.model_adapter.call_model', 'prototype.semantic_review.call_model',
                       'prototype.quality_review.call_model'):
            stack.enter_context(patch(target, side_effect=forbidden('provider')))
        records = [compare_case(case, cases['baselines']) for case in cases['cases']]
    source_paths = [ROOT / 'prototype' / filename for filename in (
        'revision.py', 'session_store.py', 'engine.py', 'computed_facts.py', 'provenance.py',
        'triage.py', 'scope_validation.py')]
    source_paths.append(Path(__file__).resolve())
    result = {'schema': 'lunheng.revision-benchmark.v1', 'started_at_utc': started.isoformat(),
        'completed_at_utc': datetime.now(timezone.utc).isoformat(),
        'case_dataset_sha256': actual_sha, 'frozen_at_utc': cases['frozen_at_utc'],
        'planned_cases': len(records), 'passed_cases': sum(r['passed'] for r in records),
        'valid_cases': sum(r['expected']['acceptance'] == 'valid' for r in records),
        'invalid_cases': sum(r['expected']['acceptance'] == 'reject' for r in records),
        'auto_closed_count': sum(r['auto_closed_count'] for r in records),
        'provider_calls': calls['provider'], 'network_attempts': calls['network'],
        'families': {name: {'total': sum(r['family'] == name for r in records),
                           'passed': sum(r['family'] == name and r['passed'] for r in records)}
                     for name in sorted({r['family'] for r in records})},
        'source_sha256': {str(p.relative_to(ROOT)).replace('\\', '/'): sha(p) for p in source_paths},
        'adapter_contract': {'dependency_keys': DEPENDENCY_KEYS,
            'location': 'Stable paragraph ID and physical page; array-index changes retained in raw status.',
            'context': 'Exact whole-paragraph content_hash equality for a unique quote occurrence.',
            'auto_close': 'Forbidden closed/resolved/verified/fixed statuses or true auto_closed/resolved fields.',
            'invalid_material': 'May be rejected at current-session construction or revision validation; stages reported separately.'},
        'limitations': ['Deterministic software contract checks, not model accuracy.',
            'Known V4 actual audit plus synthetic injected semantics; no new provider trial.',
            'Synthetic PDF extraction fixture checks scope, not real extraction quality.',
            'No independent human evaluation or measured real-user outcomes.'],
        'records': records}
    result['passed'] = (result['passed_cases'] == result['planned_cases'] and
                        result['provider_calls'] == 0 and result['network_attempts'] == 0)
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    attempts = output.parent / 'revision_benchmark_attempts'
    attempts.mkdir(exist_ok=True)
    attempt_path = attempts / (started.strftime('%Y%m%dT%H%M%S_%fZ') + '.json')
    result['attempt_file'] = str(attempt_path.relative_to(output.parent)).replace('\\', '/')
    encoded = json.dumps(result, ensure_ascii=False, indent=2) + '\n'
    attempt_path.write_text(encoded, encoding='utf-8')
    output.write_text(encoded, encoding='utf-8')
    print(json.dumps({key: result[key] for key in ('planned_cases', 'passed_cases', 'auto_closed_count',
        'provider_calls', 'network_attempts', 'passed')}, ensure_ascii=True))
    for record in records:
        if not record['passed']:
            print(json.dumps({'failed_case': record['id'], 'failed_checks': [key for key, value in
                record['checks'].items() if not value], 'actual': record['actual']}, ensure_ascii=True))
    return 0 if result['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
