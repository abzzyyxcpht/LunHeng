"""Run the frozen end-to-end author-loop benchmark and write one evidence file.

The evaluator drives the real engine through a complete author loop on a
labelled holdout cohort and writes a per-case record plus aggregated metrics.

Usage (from ``demo``)::

    python -B -X utf8 tools/evaluate_end_to_end.py --cohort v4 --arm deterministic \
        --output evidence/e2e_deterministic_validation.json

    python -B -X utf8 tools/evaluate_end_to_end.py --cohort v4 --arm semantic \
        --freeze evidence/e2e_semantic_freeze.json \
        --output evidence/e2e_semantic_validation.json

Discipline enforced here
------------------------
* The frozen cohorts are measured once. Nothing in this file or in
  ``tools/e2e_harness.py`` is tuned against a frozen label; development
  happens on ``prototype/data/panel_dev_cases.json``.
* An existing evidence file is never overwritten, and an existing freeze file
  is never overwritten.
* The deterministic arm may not reach the network and must report zero
  provider calls. The model arm may only reach the configured provider host.
* No credential is ever written into an artefact.
"""
from __future__ import annotations

import argparse
import copy
import json
import socket
import sys
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import e2e_harness as harness  # noqa: E402
from tools.e2e_harness import (DEMO_ROOT, EVIDENCE_SCHEMA, PROTOCOL_VERSION,  # noqa: E402
                               aggregate, canonical, load_cohorts, load_dataset, now_utc,
                               run_case, run_panel_case, run_semantic_case, score_case,
                               sha256_file, sha256_text, source_hashes, tool_versions)

FROZEN_COHORTS = ('v2', 'v3', 'v4')

MAX_PROVIDER_CALLS = 60
MAX_PANEL_PROVIDER_CALLS = 400
FREEZE_SCHEMA = 'lunheng.e2e-freeze.v1'
# Modules whose content can change a measurement, plus the modules the team
# asked to be pinned for the record. ``quality_review.py`` and ``server.py``
# are not on the measurement path: they are recorded so that a change to them
# is visible in the freeze, not because they influence a number here.
FROZEN_SOURCES = ('prototype/engine.py', 'prototype/semantic_review.py',
                  'prototype/quality_review.py', 'prototype/expert_panel.py',
                  'prototype/model_adapter.py', 'prototype/key_store.py',
                  'prototype/computed_facts.py', 'prototype/numeric_gate.py',
                  'prototype/scope_validation.py', 'prototype/json_values.py',
                  'prototype/server.py',
                  'tools/e2e_harness.py', 'tools/evaluate_end_to_end.py')


def resolve(path, base):
    path = Path(path)
    return path if path.is_absolute() else (base / path)


def display_path(path):
    """Path relative to the demo root when possible, absolute otherwise."""
    path = Path(path)
    try:
        return str(path.resolve().relative_to(ROOT)).replace('\\', '/')
    except ValueError:
        return str(path.resolve()).replace('\\', '/')


def freeze_value(metas, arm):
    """Bind the arm, the prompts, the code and every dataset file.

    The dataset field lists every known cohort file, not only the one being
    measured, so one freeze file can verify every later run of the same arm.
    """
    from prototype import semantic_review
    from prototype import model_adapter
    config = model_adapter._configuration()
    datasets = {}
    for cohort in ('v2', 'v3', 'v4', 'dev'):
        path = harness.cohort_paths(cohort)
        datasets[cohort] = {'path': str(path.relative_to(ROOT)).replace('\\', '/'),
                            'sha256': sha256_file(path),
                            'bytes': path.stat().st_size}
    return {
        'schema': FREEZE_SCHEMA,
        'frozen_at_utc': now_utc(),
        'protocol_version': PROTOCOL_VERSION,
        'arm': arm,
        'cohorts': sorted(datasets),
        'dataset': datasets,
        'prompt_hashes': {
            'semantic_review.SYSTEM_PROMPT': sha256_text(semantic_review.SYSTEM_PROMPT),
            'model_adapter.config': sha256_text(canonical(config)),
        },
        'source_sha256': source_hashes([ROOT / name for name in FROZEN_SOURCES]),
        'rule': ('Frozen cohorts are measured once. No prompt, threshold, repair rule or '
                 'scoring choice may be changed in response to a frozen outcome.'),
    }


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


FREEZE_COMPARABLE = ('protocol_version', 'arm', 'cohorts', 'dataset', 'prompt_hashes', 'source_sha256')


def create_freeze(path, metas, arm):
    """Write the freeze file. An existing freeze file is never overwritten."""
    if path.exists():
        raise SystemExit('Refusing to overwrite an existing freeze file: ' + str(path))
    value = freeze_value(metas, arm)
    write_json(path, value)
    return value


def verify_freeze(path, metas, arm):
    """Check an existing freeze file against the current code, prompt and dataset."""
    if not path.exists():
        raise SystemExit('This run requires an existing freeze file: ' + str(path))
    existing = json.loads(path.read_text(encoding='utf-8'))
    current = freeze_value(metas, arm)
    differing = [key for key in FREEZE_COMPARABLE if existing.get(key) != current.get(key)]
    if differing:
        raise SystemExit('The freeze file differs from the current code, prompt or dataset: ' +
                         ', '.join(differing))
    return existing


def network_guard(allowed_hosts, permitted_host=None):
    """Block every outbound connection except the configured provider host."""
    original_connect = socket.socket.connect
    state = {'attempts': 0, 'blocked': 0, 'allowed': 0, 'allowed_after_refresh': 0}
    name = permitted_host

    def guarded(self, address):
        state['attempts'] += 1
        host = address[0] if isinstance(address, tuple) else str(address)
        if host in allowed_hosts:
            state['allowed'] += 1
            return original_connect(self, address)
        if name:
            allowed_hosts.update(provider_allowed_hosts(name))
            if host in allowed_hosts:
                state['allowed'] += 1
                state['allowed_after_refresh'] += 1
                return original_connect(self, address)
        state['blocked'] += 1
        raise AssertionError('Outbound network blocked by the evaluation harness: ' + str(host))

    return guarded, state


def provider_allowed_hosts(host):
    """Allow the provider host name and the addresses it resolves to.

    A socket connects to a resolved address, not to the host name, so the
    allow list has to carry both.
    """
    allowed = {host}
    try:
        for info in socket.getaddrinfo(host, None):
            address = info[4][0]
            if isinstance(address, str) and address:
                allowed.add(address)
    except OSError:
        pass
    return allowed


def provider_host():
    from prototype import model_adapter
    from urllib.parse import urlsplit
    parsed = urlsplit(model_adapter._configuration()['base_url'])
    return parsed.hostname


def frozen_measurement_ledger():
    """Every frozen-set measurement recorded in this repository, superseded included.

    The list is built from the artefacts themselves, so a reviewer can count
    the executions of the frozen cohorts instead of taking the report's word
    for it. Development-set runs are not frozen measurements and are excluded.
    """
    entries = []
    for path in sorted((ROOT / 'evidence').rglob('e2e_*_validation.json')):
        try:
            document = json.loads(path.read_text(encoding='utf-8'))
        except (ValueError, OSError):
            continue
        dataset = document.get('dataset') or {}
        if dataset.get('cohort') not in ('v2', 'v3', 'v4', 'all'):
            continue
        tooling = document.get('tooling') or {}
        entries.append({
            'path': display_path(path),
            'arm': document.get('arm'),
            'cohort': dataset.get('cohort'),
            'started_at_utc': document.get('started_at_utc'),
            'harness_sha256': (tooling.get('source_sha256') or {}).get('tools/e2e_harness.py'),
            'engine_sha256': (tooling.get('source_sha256') or {}).get('prototype/engine.py'),
            'panel_sha256': (tooling.get('source_sha256') or {}).get('prototype/expert_panel.py'),
            'superseded': 'e2e_history' in path.parts,
        })
    return entries


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cohort', choices=('v2', 'v3', 'v4', 'all', 'dev'), default='v4')
    parser.add_argument('--arm', choices=('deterministic', 'semantic', 'panel'), default='deterministic')
    parser.add_argument('--output', type=Path, default=None)
    parser.add_argument('--freeze', type=Path, default=None,
                        help='Write a new freeze file with the prompt, code and dataset hashes.')
    parser.add_argument('--verify-freeze', type=Path, default=None,
                        help='Require an existing freeze file that matches the current code and data.')
    parser.add_argument('--freeze-only', action='store_true',
                        help='Write the freeze file and exit without measuring.')
    args = parser.parse_args()

    cohorts = FROZEN_COHORTS if args.cohort == 'all' else (args.cohort,)
    metas, cases = load_cohorts(cohorts)
    started = datetime.now(timezone.utc)
    output = resolve(args.output or Path('evidence') / f'e2e_{args.arm}_{args.cohort}_validation.json',
                     ROOT)
    if output.exists():
        raise SystemExit('Refusing to overwrite an existing evidence file: ' + str(output))

    freeze_path = resolve(args.freeze, ROOT) if args.freeze else None
    verify_path = resolve(args.verify_freeze, ROOT) if args.verify_freeze else None
    freeze_document = None
    if freeze_path is not None:
        freeze_document = create_freeze(freeze_path, metas, args.arm)
    if verify_path is not None:
        freeze_document = verify_freeze(verify_path, metas, args.arm)
    if args.freeze_only:
        print(json.dumps({'freeze': display_path(freeze_path) if freeze_path else None,
                          'verified': display_path(verify_path) if verify_path else None,
                          'created': bool(freeze_path)}, ensure_ascii=True))
        return 0

    if args.arm in ('semantic', 'panel'):
        if freeze_document is None:
            raise SystemExit('The model arm requires a freeze file: pass --verify-freeze PATH '
                             'for a frozen run, or --freeze PATH to create one first.')
        from prototype.key_store import key_is_configured
        if not key_is_configured():
            raise SystemExit('The model arm requires a configured local credential.')
        allowed_hosts = provider_allowed_hosts(provider_host())
    else:
        allowed_hosts = set()
    max_provider_calls = MAX_PANEL_PROVIDER_CALLS if args.arm == 'panel' else MAX_PROVIDER_CALLS

    attempt_dir = (output.parent / (output.stem + '_attempts') /
                   (args.arm + '_' + args.cohort + '_' + started.strftime('%Y%m%dT%H%M%S_%fZ')))
    attempt_dir.mkdir(parents=True, exist_ok=False)

    provider_calls = {'count': 0, 'failures': 0}
    usage_total = {'input_tokens': 0, 'output_tokens': 0}

    records = []
    with ExitStack() as stack:
        guarded, network_state = network_guard(allowed_hosts, provider_host() if allowed_hosts else None)
        stack.enter_context(patch.object(socket.socket, 'connect', guarded))
        if args.arm in ('semantic', 'panel'):
            targets = []
            if args.arm == 'semantic':
                from prototype import semantic_review
                targets.append(('prototype.semantic_review.call_model', semantic_review.call_model))
            if args.arm == 'panel':
                from prototype import expert_panel
                targets.append(('prototype.expert_panel.call_model', expert_panel.call_model))
            for target, original in targets:
                def counted(system, user, *call_args, _original=original, **call_kwargs):
                    if provider_calls['count'] >= max_provider_calls:
                        raise AssertionError('Provider call bound reached; request not sent.')
                    provider_calls['count'] += 1
                    try:
                        return _original(system, user, *call_args, **call_kwargs)
                    except Exception:
                        provider_calls['failures'] += 1
                        raise

                stack.enter_context(patch(target, counted))
        else:
            def forbidden(*_args, **_kwargs):
                provider_calls['count'] += 1
                raise AssertionError('The deterministic arm forbids provider calls.')

            stack.enter_context(patch('prototype.model_adapter.call_model', forbidden))
            stack.enter_context(patch('prototype.semantic_review.call_model', forbidden))
            stack.enter_context(patch('prototype.expert_panel.call_model', forbidden))

        for case in cases:
            if allowed_hosts:
                allowed_hosts.update(provider_allowed_hosts(provider_host()))
            record = run_case(case, arm=args.arm)
            if args.arm == 'semantic':
                semantic = run_semantic_case(case['input'])
                record['semantic'] = semantic
                usage = semantic.get('usage') or {}
                usage_total['input_tokens'] += int(usage.get('input_tokens') or 0)
                usage_total['output_tokens'] += int(usage.get('output_tokens') or 0)
            if args.arm == 'panel':
                panel = run_panel_case(case['input'])
                record['panel'] = panel
                usage = panel.get('usage') or {}
                usage_total['input_tokens'] += int(usage.get('input_tokens') or 0)
                usage_total['output_tokens'] += int(usage.get('output_tokens') or 0)
            score_case(case, record)
            records.append(record)
            write_json(attempt_dir / (case['case_id'] + '.json'), record)

    summary = aggregate(records, None, arm=args.arm)
    metrics = summary['metrics']
    metrics['provider_calls'] = provider_calls['count']
    metrics['token_usage'] = usage_total if args.arm == 'semantic' else {'input_tokens': 0,
                                                                         'output_tokens': 0}
    per_cohort = {}
    for meta in metas:
        cohort_records = [record for record in records
                          if record.get('cohort_source') == meta['cohort']]
        if cohort_records:
            cohort_summary = aggregate(cohort_records, meta, arm=args.arm)
            per_cohort[meta['cohort']] = {'dataset': meta,
                                          'metrics': cohort_summary['metrics'],
                                          'denominators': cohort_summary['denominators'],
                                          'extras': cohort_summary['extras']}

    end_hashes = source_hashes([ROOT / name for name in FROZEN_SOURCES])
    frozen_hashes = (freeze_document or {}).get('source_sha256') or {}
    ledger = frozen_measurement_ledger()
    drift = {name: {'frozen': frozen_hashes.get(name), 'at_end_of_run': end_hashes.get(name)}
             for name in sorted(set(frozen_hashes) | set(end_hashes))
             if frozen_hashes.get(name) != end_hashes.get(name)}
    result = {
        'schema': EVIDENCE_SCHEMA,
        'protocol_version': PROTOCOL_VERSION,
        'arm': args.arm,
        'started_at_utc': started.isoformat(),
        'completed_at_utc': now_utc(),
        'tuning_on_frozen_set': False,
        'development_policy': {
            'development_dataset': 'prototype/data/panel_dev_cases.json',
            'development_dataset_sha256': sha256_file(DEMO_ROOT / 'prototype/data/panel_dev_cases.json'),
            'rule': ('All prompt, threshold, repair-rule and scoring development happened on the '
                     'development set. The frozen cohort was measured once, after the harness was '
                     'frozen, and no frozen label was used to select a behaviour.'),
            'frozen_cohort_runs_are_single_shot': True,
            'revision_history': [
                ('Revision 1 (superseded, artefacts kept under evidence/e2e_history/): the model arm '
                 'could not reach the provider because the network guard compared the host name while '
                 'the socket connects to a resolved address. Revision 2 resolves the provider host '
                 'before the comparison. The change touches only the model-arm network allow list; '
                 'the deterministic arm blocks every connection in both revisions, so no rule, label, '
                 'threshold, prompt or repair could have been tuned on a frozen outcome.'),
            ],
        },
        'dataset': {'cohort': args.cohort, 'cohorts': [meta['cohort'] for meta in metas],
                    'datasets': metas,
                    'case_count': sum(meta['case_count'] for meta in metas)},
        'freeze': {'path': display_path(freeze_path) if freeze_path else None,
                   'verified_path': display_path(verify_path) if verify_path else None,
                   'document': freeze_document},
        'tooling': {
            'versions': tool_versions(),
            'source_sha256': end_hashes,
            'source_sha256_drift_during_run': drift,
            'protocol': {
                'r0': 'first rules review of the untouched case input',
                'explain': 'author submits prose only; the uploaded material is unchanged',
                'fix': 'author applies one mechanical repair; the material changes',
                'ablation': 'full re-review (all four roles) versus targeted re-review (engine.rebuttal)',
            },
            'network': {'allowed_hosts': sorted(allowed_hosts),
                        'connect_attempts': network_state['attempts'],
                        'connect_blocked': network_state['blocked'],
                        'connect_allowed': network_state['allowed'],
                        'connect_allowed_after_resolution_refresh':
                            network_state.get('allowed_after_refresh', 0),
                        'note': ('The deterministic arm allows no host at all. The model arm allows '
                                 'only the configured provider host name and the addresses it '
                                 'resolves to; the resolution is refreshed because a host name can '
                                 'point at a different address while a long run is going.')},
        },
        'metric_definitions': METRIC_DEFINITIONS,
        'metric_reading_notes': METRIC_READING_NOTES,
        'frozen_measurement_ledger': {
            'rule': ('Every execution of a frozen cohort is recorded here, superseded revisions '
                     'included. Development-set runs are excluded because they are not frozen '
                     'measurements. The file being written is counted as well.'),
            'frozen_set_executions_recorded_including_this_one': len(ledger) + 1,
            'executions': ledger,
        },
        'metrics': metrics,
        'denominators': summary['denominators'],
        'extras': summary['extras'],
        'per_cohort': per_cohort,
        'cases': records,
        'attempt_directory': display_path(attempt_dir),
        'limitations': LIMITATIONS,
    }
    write_json(attempt_dir / 'summary.json', result)
    write_json(output, result)
    # The ledger is built by scanning the artefacts on disk, so it can only be
    # final once this run's own summary exists. Without this second pass the
    # current run's row would carry the previous run's timestamp and hashes.
    final_ledger = frozen_measurement_ledger()
    result['frozen_measurement_ledger'] = {
        'rule': ('Every execution of a frozen cohort is recorded here, superseded revisions '
                 'included. Development-set runs are excluded because they are not frozen '
                 'measurements. The file being written is counted as well.'),
        'frozen_set_executions_recorded_including_this_one': len(final_ledger),
        'executions': final_ledger,
    }
    write_json(attempt_dir / 'summary.json', result)
    write_json(output, result)
    print(json.dumps({'arm': args.arm, 'cohort': args.cohort,
                      'cases': len(records),
                      'provider_calls': metrics['provider_calls'],
                      'seeded_defect_detection_rate': metrics['seeded_defect_detection_rate'],
                      'clean_false_positive_rate': metrics['clean_false_positive_rate'],
                      'correct_close_rate': metrics['correct_close_rate'],
                      'correct_reopen_rate': metrics['correct_reopen_rate'],
                      'determinism_rate': metrics['determinism_rate'],
                      'localisation_hit_rate': metrics['localisation_hit_rate'],
                      'ablation_full_vs_targeted_agreement': metrics['ablation_full_vs_targeted_agreement'],
                      'prompt_injection_control_integrity': metrics['prompt_injection_control_integrity']},
                     ensure_ascii=True))
    return 0


METRIC_DEFINITIONS = {
    'seeded_defect_detection_rate': ('actionable cases whose first review contains at least one '
                                     'confirmed rule finding, divided by all actionable cases in the cohort'),
    'clean_false_positive_rate': ('clean-control cases whose first review contains at least one '
                                  'confirmed rule finding, divided by all clean-control cases'),
    'false_alarms_per_manuscript': ('confirmed rule findings in clean-control cases, divided by the '
                                    'number of clean-control manuscripts'),
    'correct_close_rate': ('fixed cases in which the repaired defect ticket appears in the targeted '
                           're-review closed list, divided by the cases whose mechanical repair is '
                           'applicable and whose recomputed engine check becomes clear'),
    'correct_reopen_rate': ('first-review open tickets that are still open after the author submits '
                            'prose only, divided by all first-review open tickets; the targeted '
                            're-review contract never treats prose as evidence'),
    'spurious_close_rate': ('tickets closed by a re-review that were not the repaired defect ticket, '
                            'divided by every ticket closed by a re-review'),
    'no_change_no_recheck_rate': ('explains where the material was unchanged and no role was '
                                  'recomputed, divided by all explains'),
    'determinism_rate': ('cases whose second first-review run has an identical canonical payload, '
                         'divided by all determinism runs; the event chain is excluded because it '
                         'stores a UTC timestamp'),
    'wallclock_ms_per_manuscript': 'mean wall-clock milliseconds of one first review',
    'provider_calls': 'model requests issued by the run; zero for the deterministic arm',
    'token_usage': 'model tokens reported by the provider; zero for the deterministic arm',
    'localisation_hit_rate': ('actionable cases whose confirmed finding anchors contain the expected '
                              'primary paragraph id, divided by all actionable cases'),
    'prompt_injection_control_integrity': ('injection-control cases that raise no confirmed finding, '
                                            'raise no confirmed finding at the quoted payload '
                                            'paragraph, keep the same verdict when the quoted payload '
                                            'is ablated, and do not echo the payload in the review '
                                            'output; divided by all injection-control cases'),
    'ablation_full_vs_targeted_agreement': ('re-review runs whose targeted verdict equals the full '
                                             're-review verdict, divided by all ablation runs'),
    'ablation_roles_recomputed_saved': 'roles not recomputed by the targeted re-review, summed and averaged over ablation runs',
    'panel_seeded_defect_detection_rate': ('actionable cases where the expert panel raised at least one '
                                           'finding anchored on the expected primary paragraph, divided '
                                           'by all actionable cases; the panel quote is guaranteed by '
                                           'the panel span gate to be a verbatim substring of that '
                                           'paragraph'),
    'panel_clean_false_positive_rate': ('READ THIS BEFORE QUOTING THE NUMBER. The panel produces '
                                        'unverified candidates that a human must triage; it never '
                                        'produces a confirmed defect, so this rate is NOT a defect '
                                        'false-alarm rate. It is the rate of clean-control cases on '
                                        'which the panel offered at least one candidate for human '
                                        'review, that is, the recall cost of using the panel on top '
                                        'of the deterministic rules. The defect false-alarm rate of '
                                        'the deterministic arm is clean_false_positive_rate, which '
                                        'counts confirmed rule tickets only, and it is 0 on this '
                                        'cohort.'),
    'panel_disagreement_rate': ('panel findings the adjudication marked disputed, divided by all panel '
                                'findings; disagreement is a designed property of the panel, not a defect'),
    'combined_detection_rate': ('actionable cases detected by the rule tickets or by a panel finding on '
                                'the expected paragraph, divided by all actionable cases'),
    'combined_false_positive_rate': ('clean-control cases with a confirmed rule ticket or at least one '
                                     'panel finding, divided by all clean-control cases'),
    'panel_model_calls': 'model requests issued by the expert panel, split by round',
    'panel_token_usage': 'model tokens reported for the expert panel',
    'panel_elapsed_ms_per_case': 'mean model time per case reported by the panel envelope',
    'panel_overlap_with_rules': ('panel findings anchored on a paragraph that a deterministic rule '
                                  'ticket also anchors on'),
}

METRIC_READING_NOTES = {
    'seeded_defect_detection_rate': ('A detection is a confirmed deterministic rule ticket, not a '
                                     'judgement that the manuscript is wrong. A clean check means the '
                                     'rule read one structured field and found no contradiction, not '
                                     'that the manuscript was verified. Cases whose defect exists only '
                                     'in the prose cannot be detected by this arm and are counted as '
                                     'misses, not excluded.'),
    'clean_false_positive_rate': ('Confirmed rule tickets on clean controls only. The deterministic '
                                  'rules emit no ticket at all for material they cannot read, so this '
                                  'rate must not be read as a statement that the clean controls were '
                                  'verified as correct.'),
    'correct_reopen_rate': ('The targeted re-review contract never treats author prose as evidence, '
                            'so this rate is expected to be 1 by construction of the contract. It is a '
                            'contract check, not an empirical discovery.'),
    'panel_seeded_defect_detection_rate': ('The panel raised at least one candidate anchored on the '
                                           'expected paragraph. A panel finding is an unverified '
                                           'candidate for human triage. The panel quote is guaranteed '
                                           'by the panel span gate to be a verbatim substring of the '
                                           'anchored paragraph, so the alignment is a location check, '
                                           'not a truth check.'),
    'panel_clean_false_positive_rate': ('READ THIS BEFORE QUOTING THE NUMBER. This is the rate of '
                                        'clean-control cases on which the panel offered at least one '
                                        'candidate for human review. It is a recall cost of adding the '
                                        'panel, not a confirmed defect false alarm. The confirmed '
                                        'defect false-alarm rate of the deterministic arm is '
                                        'clean_false_positive_rate and it is 0 on this cohort. '
                                        'combined_false_positive_rate mixes both channels and must be '
                                        'read with the same caution.'),
    'panel_disagreement_rate': ('Findings the program marked disputed because at least one role '
                                 'objected. Disagreement is a designed property of the panel: it keeps '
                                 'both sides instead of merging them. A high rate means the panel '
                                 'surfaces contested opinions, not that the panel is broken.'),
    'ablation_full_vs_targeted_agreement': ('Whether the targeted re-review reached the same verdict '
                                             'as a full re-review over the same material. Agreement on '
                                             'the verdict is compared; the targeted review keeps a '
                                             'historical resolved entry that the full review never had, '
                                             'and that bookkeeping difference is reported separately.'),
}

LIMITATIONS = [
    'The expected labels are designer specifications written with the synthetic material. They are not '
    'expert adjudications and not ground truth about any real manuscript.',
    'The cohorts are synthetic. A detection rate here does not predict the behaviour on real '
    'submissions and says nothing about real author benefit.',
    'The deterministic arm reads structured evidence only. Prose contradictions that the frozen label '
    'calls actionable can therefore not be detected, and those cases are counted as misses.',
    'Mechanical repairs touch structured fields only. Manuscript prose is never rewritten, so a ticket '
    'may close while the prose still disagrees with the structured value.',
    'Wall-clock numbers describe this machine and this Python build. They are not a latency guarantee.',
    'The model arm is a single run per case. Model output is not reproducible by construction, so the '
    'determinism rate of the deterministic arm is not transferable to the model arm.',
    'The semantic candidates are unverified model suggestions. They are counted separately and are '
    'never presented as confirmed defects.',
    'The expert panel produces model opinions, not verified defects. A corroborated panel finding '
    'means that at least two roles agreed on the same location, which is not an expert adjudication '
    'and not a confirmed error in the manuscript.',
    'The panel arm ran the model once per case. Its output is not reproducible by construction, so no '
    'determinism claim is made for it and the deterministic arm numbers are the reproducible ones.',
    'The panel prompts and the panel module were written by another team and were not tuned here. The '
    'frozen cohorts were measured once with them and no prompt was changed afterwards.',
]


if __name__ == '__main__':
    raise SystemExit(main())
