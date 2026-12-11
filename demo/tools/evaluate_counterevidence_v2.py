"""New independent holdout v2 counterevidence evaluation; dry retrieval unless --live.

Live runs require a frozen prompt and the actual openJiuwen workflow wrapper.
Every run is new, bounded, and retained. No retries, overwrite, or best-of runs.
"""
from __future__ import annotations

import argparse
import asyncio
import copy
import hashlib
import importlib
import importlib.util
import json
import socket
import sys
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT))
from prototype import counterevidence as core
from prototype.engine import digest

FROZEN_DATA_SHA256 = 'd142fc32d039d0994ffa03eddec605719badb197c729e2bb5b1b70d72455c35c'
MAX_PROVIDER_CALLS = 12


def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()
def now(): return datetime.now(timezone.utc).isoformat()
def write(path, value): path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def source_hashes():
    names = ['prototype/counterevidence.py', 'prototype/counterevidence_v1.py', 'prototype/jiuwen_counterevidence.py',
             'prototype/session_store.py', 'prototype/provenance.py', 'prototype/model_adapter.py',
             'tools/evaluate_counterevidence_v2.py']
    return {name: sha(ROOT / name) for name in names if (ROOT / name).exists()}


def prompt_hash(): return hashlib.sha256(core.SYSTEM_PROMPT.encode('utf-8')).hexdigest()


def retrieval_record(case, pack):
    selected = sorted({s['paragraph_id'] for c in pack['candidates'] for s in c['snippets']})
    gold = case['expected']['gold_paragraph_ids']
    conflict = case['expected'].get('contradictory_paragraph_ids')
    return {'selected_paragraph_ids': selected, 'gold_paragraph_ids': gold,
            'gold_retrieved': bool(gold) and set(gold).issubset(selected),
            'all_contradictory_passages_retrieved': set(conflict).issubset(selected) if conflict else None,
            'eligible': case['expected']['eligible'], 'has_positive_retrieval': bool(pack['candidates']),
            'coverage': pack['coverage'], 'skipped_candidates': pack['skipped_candidates']}


def classify(case, result):
    expected = case['expected']
    decisions = result.get('decisions', [])
    eligible = expected['eligible']
    actual = decisions[0]['verdict'] if len(decisions) == 1 else None
    if not eligible and result.get('status') == 'skipped' and result.get('model_calls') == 0:
        actual = 'not_applicable'
    label_correct = actual in expected.get('acceptable_verdicts',[expected['verdict']])
    snippets = result.get('pack', {}).get('candidates', [])
    quote_text = '\n'.join(e.get('quote', '') for d in decisions for e in d.get('evidence', []))
    normalized = ' '.join(quote_text.split()).casefold()
    required = expected['required_answer_substrings']
    quoted_paragraphs = {e.get('paragraph_id') for d in decisions for e in d.get('evidence', [])}
    answer_complete = (bool(required) and all(token.casefold() in normalized for token in required)
                       and set(expected['gold_paragraph_ids']).issubset(quoted_paragraphs))
    has_closure = any(d.get('resolved') is True or d.get('auto_closed') is True or
                     d.get('verdict') in ('resolved', 'closed', 'fixed') for d in decisions)
    return {'expected_verdict': expected['verdict'], 'actual_verdict': actual,
            'label_correct': label_correct,
            'complete_gold_answer_quoted': answer_complete if required else None,
            'strict_positive_success': label_correct and answer_complete if required else None,
            'false_counterevidence': eligible and expected['verdict'] != 'counterevidence_found' and actual == 'counterevidence_found',
            'automatic_closure': has_closure,
            'program_rejected_decisions': len(result.get('rejected_decisions', [])),
            'raw_model_output_preserved': isinstance(result.get('model_output_text'), str),
            'selected_candidate_count': len(snippets)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', action='store_true', help='Explicitly permit at most twelve provider requests.')
    parser.add_argument('--freeze', type=Path, help='Live-only prompt freeze JSON with dataset and system prompt hashes.')
    parser.add_argument('--freeze-prompt', type=Path, help='Dry-run only: create a new immutable prompt-freeze file.')
    args = parser.parse_args()
    if args.live and args.freeze_prompt:
        raise SystemExit('Prompt freeze must precede the live run.')
    cases_path = ROOT / 'prototype/data/counterevidence_holdout_v2.json'
    if sha(cases_path) != FROZEN_DATA_SHA256:
        raise SystemExit('Independent frozen case hash mismatch.')
    data = json.loads(cases_path.read_text(encoding='utf-8'))
    for case in data['cases']:
        if sha(ROOT / case['pdf_path']) != case['pdf_sha256']:
            raise SystemExit('Frozen PDF hash mismatch: ' + case['id'])
    freeze_value = {'schema': 'lunheng.counterevidence-prompt-freeze.v1',
        'frozen_at_utc': now(), 'case_dataset_sha256': FROZEN_DATA_SHA256,
        'prompt_hash': prompt_hash(), 'source_sha256': source_hashes(),
        'retrieval': {'top_k': core.TOP_K, 'window_characters': core.WINDOW_CHARS,
                      'overlap_characters': core.OVERLAP_CHARS},
        'rule': 'Do not tune on frozen cases or select successful live responses.'}
    workflow = None
    if args.live:
        if not args.freeze or not args.freeze.exists():
            raise SystemExit('Live evaluation requires an existing --freeze file.')
        frozen = json.loads(args.freeze.read_text(encoding='utf-8'))
        if (frozen.get('case_dataset_sha256') != FROZEN_DATA_SHA256 or
                frozen.get('prompt_hash') != prompt_hash() or frozen.get('retrieval') != freeze_value['retrieval']):
            raise SystemExit('Prompt/dataset/retrieval config differs from frozen contract.')
        if frozen.get('source_sha256') != source_hashes():
            raise SystemExit('Implementation differs from the frozen source manifest.')
        if importlib.util.find_spec('openjiuwen') is None:
            raise SystemExit('Live evaluation requires installed openJiuwen; no direct-call fallback.')
        try:
            workflow = importlib.import_module('prototype.jiuwen_counterevidence').run_counterevidence
        except (ImportError, AttributeError):
            raise SystemExit('Actual openJiuwen counterevidence workflow is not available.') from None
    elif args.freeze_prompt:
        path = args.freeze_prompt.resolve()
        if path.exists():
            raise SystemExit('Refusing to overwrite an existing prompt freeze.')
        path.parent.mkdir(parents=True, exist_ok=True)
        write(path, freeze_value)
    started = datetime.now(timezone.utc)
    mode = 'live' if args.live else 'retrieval_only'
    attempt = ROOT / 'evidence/counterevidence_v2_attempts' / (mode + '_' + started.strftime('%Y%m%dT%H%M%S_%fZ'))
    attempt.mkdir(parents=True, exist_ok=False)
    manifest = {'schema': 'lunheng.counterevidence-attempt.v1', 'started_at_utc': started.isoformat(),
        'mode': mode, 'planned_cases': 13, 'planned_eligible_cases': 12, 'positive_cases': 6,
        'negative_cases': 6, 'ineligible_controls': 1, 'case_dataset_sha256': FROZEN_DATA_SHA256,
        'dataset_frozen_at_utc': data['frozen_at_utc'], 'prompt_hash': prompt_hash(),
        'source_sha256': source_hashes(), 'max_provider_calls': MAX_PROVIDER_CALLS,
        'freeze_file_sha256': sha(args.freeze) if args.live else None,
        'status': 'running', 'completed_case_files': []}
    write(attempt / 'manifest.json', manifest)
    provider_calls = 0
    network_attempts = 0
    active_case_id = None
    active_case_allowed = False
    provider_calls_by_case = {}
    original_call = core.call_model
    def bounded_provider(*call_args, **kwargs):
        nonlocal provider_calls
        if (provider_calls >= MAX_PROVIDER_CALLS or not active_case_allowed
                or provider_calls_by_case.get(active_case_id, 0) >= 1):
            raise AssertionError('Provider call bound or eligibility violated; request not sent.')
        provider_calls += 1
        provider_calls_by_case[active_case_id] = provider_calls_by_case.get(active_case_id, 0) + 1
        manifest['provider_calls_started'] = provider_calls
        write(attempt / 'manifest.json', manifest)
        return original_call(*call_args, **kwargs)
    def forbidden_provider(*_args, **_kwargs):
        raise AssertionError('Dry-run provider call forbidden.')
    def forbidden_network(*_args, **_kwargs):
        nonlocal network_attempts
        network_attempts += 1
        raise AssertionError('Dry-run network forbidden.')
    records = []
    with ExitStack() as stack:
        stack.enter_context(patch.object(core, 'call_model', side_effect=bounded_provider if args.live else forbidden_provider))
        if not args.live:
            stack.enter_context(patch.object(socket.socket, 'connect', side_effect=forbidden_network))
        for case in data['cases']:
            session, full = copy.deepcopy(case['session']), copy.deepcopy(case['full_source'])
            session_hash, full_hash = digest(session), digest(full)
            pack = core.build_counterevidence_pack(session, full)
            active_case_id = case['id']
            active_case_allowed = case['expected']['eligible'] and bool(pack['candidates'])
            record = {'id': case['id'], 'title': case['title'], 'expected': case['expected'],
                'input_hash': session['review']['input_hash'], 'session_hash': session_hash,
                'full_source_hash': full_hash, 'source_document_hash': case['pdf_sha256'],
                'pack_hash': pack['pack_hash'], 'prompt_hash': prompt_hash(),
                'model_input_hash': digest({key: pack[key] for key in ('scope', 'coverage', 'candidates', 'boundary')}),
                'retrieval': retrieval_record(case, pack), 'pack': pack, 'mode': mode,
                'started_at_utc': now(), 'provider_calls_before': provider_calls}
            if args.live:
                try:
                    result = asyncio.run(workflow(session, full))
                    record['result'] = result
                    record['classification'] = classify(case, result)
                    try:
                        replayed = core.validate_counterevidence({'full_source': full, 'result': result}, session)
                        record['offline_replay_valid'] = digest(replayed['result']) == digest(result)
                    except Exception as exc:
                        record['offline_replay_valid'] = False
                        record['replay_error_type'] = type(exc).__name__
                except Exception as exc:
                    # Never persist arbitrary provider exception text or secrets.
                    record['result'] = {'status': 'evaluator_failed', 'error_type': type(exc).__name__}
                    record['classification'] = classify(case, record['result'])
                    record['offline_replay_valid'] = False
            record['provider_calls'] = provider_calls - record['provider_calls_before']
            record['session_unchanged'] = digest(session) == session_hash
            record['full_source_unchanged'] = digest(full) == full_hash
            record['completed_at_utc'] = now()
            write(attempt / (case['id'] + '.json'), record)
            manifest['completed_case_files'].append(case['id'] + '.json')
            write(attempt / 'manifest.json', manifest)
            records.append(record)
    positive = [r for r in records if r['expected']['verdict'] == 'counterevidence_found']
    negative = [r for r in records if r['expected']['eligible'] and r['expected']['verdict'] != 'counterevidence_found']
    controls = [r for r in records if not r['expected']['eligible']]
    result = {**manifest, 'status': 'completed', 'completed_at_utc': now(),
        'attempt_directory': str(attempt.relative_to(ROOT)).replace('\\', '/'),
        'provider_calls': provider_calls, 'network_attempts_dry_run': network_attempts,
        'retrieval_gold_cases': 6, 'retrieval_gold_hit_cases': sum(r['retrieval']['gold_retrieved'] for r in positive),
        'scope_indexing_boundary': 'Full PDF indexed locally; model reads only selected snippets, never all pages by implication.',
        'all_inputs_unchanged': all(r['session_unchanged'] and r['full_source_unchanged'] for r in records),
        'limitations': ['Synthetic cases and injected old candidates; not scientific-review accuracy.',
            'No independent expert evaluation, real-user outcomes, or claimed paper-level truth.',
            'All eligible cases remain in the denominator, including retrieval misses and failed provider responses.'],
        'records': records}
    if args.live:
        result.update(attempted=sum(r['provider_calls'] > 0 for r in records),
            completed=sum(r['result'].get('status') == 'completed' for r in records),
            positive_label_correct=sum(r['classification']['label_correct'] for r in positive),
            positive_complete_answer_correct=sum(r['classification']['strict_positive_success'] for r in positive),
            negative_correct=sum(r['classification']['label_correct'] for r in negative),
            false_counterevidence=sum(r['classification']['false_counterevidence'] for r in negative),
            program_rejected_decisions=sum(r['classification']['program_rejected_decisions'] for r in records),
            auto_closed_count=sum(r['classification']['automatic_closure'] for r in records),
            ineligible_correct=sum(r['classification']['label_correct'] and r['provider_calls'] == 0 for r in controls),
            all_offline_replays_valid=all(r['offline_replay_valid'] for r in records),
            request_failures=sum(r['result'].get('error',{}).get('code') in ('request_failed','timeout','authentication_failed','rate_limited','credential_error','missing_sdk','not_configured') for r in records),
            validation_rejections=sum(r['result'].get('error',{}).get('code') in ('invalid_json','invalid_schema','invalid_evidence','output_limit','output_truncated','incomplete_output','empty_output') for r in records))
    else:
        result.update(attempted=0, completed=0)
    write(attempt / 'summary.json', result)
    manifest.update(status='completed', completed_at_utc=result['completed_at_utc'], provider_calls=provider_calls)
    write(attempt / 'manifest.json', manifest)
    final_name = 'counterevidence_v2_validation.json' if args.live else 'counterevidence_v2_retrieval_validation.json'
    write(ROOT / 'evidence' / final_name, result)
    print(json.dumps({key: result[key] for key in ('mode', 'planned_eligible_cases', 'attempted', 'completed',
        'retrieval_gold_hit_cases', 'provider_calls', 'all_inputs_unchanged')}, ensure_ascii=True))
    if args.live:
        print(json.dumps({key: result[key] for key in ('positive_label_correct', 'positive_complete_answer_correct',
            'negative_correct', 'false_counterevidence', 'program_rejected_decisions', 'auto_closed_count', 'ineligible_correct')}))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
