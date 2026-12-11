"""Deterministic evidence continuity across immutable review snapshots.

Exact occurrence and paragraph comparison describe textual relationships only.
They cannot certify that an old opinion remains valid or a concern is resolved.
No fuzzy matching, model calls, network requests, clocks or mutable caches.
"""
from __future__ import annotations

from copy import deepcopy
import hashlib

from prototype.computed_facts import compute_facts
from prototype.engine import digest

SCHEMA_VERSION = 'lunheng.revision.v1'
MATCH_SAMPLE_LIMIT = 8
STATUSES = ('unchanged', 'relocated', 'context_changed', 'ambiguous', 'missing')


def _text_hash(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def _validated_base(payload):
    # Check before entering SessionStore: a recursive baseline is never accepted,
    # including revision:null or a self-referential Python object.
    if not isinstance(payload, dict) or 'revision' in payload:
        raise ValueError('比较快照必须为不含revision的非递归会话对象')
    from prototype.session_store import SessionStore
    try:
        return SessionStore.validate_payload(payload)
    except (KeyError, TypeError, AttributeError, RecursionError):
        raise ValueError('比较快照结构无效，未生成修订报告') from None


def _context(payload):
    return {'input_hash': payload['review']['input_hash'],
            'reference_checks': payload.get('reference_checks', []),
            'provenance': payload.get('provenance')}


def _fact_delta(before, after):
    left = {fact['id']: fact for fact in compute_facts(before)['facts']}
    right = {fact['id']: fact for fact in compute_facts(after)['facts']}
    changes = []
    for fid in sorted(set(left) | set(right)):
        old, new = left.get(fid), right.get(fid)
        old_value = {key: value for key, value in old.items() if key != 'evidence'} if old else None
        new_value = {key: value for key, value in new.items() if key != 'evidence'} if new else None
        value_changed = digest(old_value) != digest(new_value)
        source_changed = digest(old.get('evidence') if old else None) != digest(new.get('evidence') if new else None)
        if value_changed or source_changed:
            changes.append({'fact_id': fid, 'values_changed': value_changed,
                            'sources_changed': source_changed,
                            'baseline_value_hash': digest(old_value),
                            'target_value_hash': digest(new_value)})
    return changes


def _map_evidence(evidence, before_paragraphs, after_paragraphs):
    old_index, old = next((index, paragraph) for index, paragraph in enumerate(before_paragraphs)
                          if paragraph['id'] == evidence['paragraph_id'])
    quote = evidence['quote']
    old_hash = _text_hash(old['text'])
    matches, count = [], 0
    # Count overlapping occurrences too: old ID or an exact whole paragraph
    # must not win over a second matching occurrence elsewhere in the document.
    for index, paragraph in enumerate(after_paragraphs):
        start = 0
        while True:
            position = paragraph['text'].find(quote, start)
            if position < 0:
                break
            count += 1
            if len(matches) < MATCH_SAMPLE_LIMIT:
                matches.append({'paragraph_id': paragraph['id'], 'paragraph_index': index,
                                'page': paragraph.get('page'), 'start': position,
                                'end': position + len(quote),
                                'content_hash': _text_hash(paragraph['text'])})
            start = position + 1
    if count == 0:
        status = 'missing'
    elif count > 1:
        status = 'ambiguous'
    elif matches[0]['content_hash'] != old_hash:
        status = 'context_changed'
    elif (matches[0]['paragraph_id'] != old['id'] or matches[0]['paragraph_index'] != old_index
          or matches[0]['page'] != old.get('page')):
        status = 'relocated'
    else:
        status = 'unchanged'
    return {'role': evidence.get('role', 'claim'), 'status': status,
            'position_unit': 'unicode-code-points', 'index_base': 0, 'end_exclusive': True,
            'original': {'paragraph_id': old['id'], 'paragraph_index': old_index,
                         'page': old.get('page'), 'quote': quote, 'content_hash': old_hash,
                         'quote_hash': _text_hash(quote)},
            'match_count': count, 'matches': matches,
            'matches_truncated': count > MATCH_SAMPLE_LIMIT,
            'match_sample_limit': MATCH_SAMPLE_LIMIT}


def _evidence_for(candidate):
    evidence = deepcopy(candidate.get('evidence') or [])
    # Older archives may lack the evidence array. Modern candidates may quote a
    # shorter primary span inside an already complete evidence span.
    if not any(item['paragraph_id'] == candidate['paragraph_id']
               and candidate['quote'] in item['quote'] for item in evidence):
        evidence.insert(0, {'paragraph_id': candidate['paragraph_id'],
                            'quote': candidate['quote'], 'role': 'claim'})
    return evidence


def _compute_validated(baseline, current):
    before = baseline['review']['input_snapshot']
    after = current['review']['input_snapshot']
    facts = _fact_delta(before, after)
    dependencies = {
        'input': digest(before) != digest(after),
        'manuscript': digest(before['manuscript']) != digest(after['manuscript']),
        'experiment': digest(before['experiment']) != digest(after['experiment']),
        'references': digest(before.get('references', [])) != digest(after.get('references', [])),
        'reference_checks': digest(baseline.get('reference_checks', [])) != digest(current.get('reference_checks', [])),
        'provenance': digest(baseline.get('provenance')) != digest(current.get('provenance')),
        'review_scope': digest(before.get('review_scope')) != digest(after.get('review_scope')),
        'fact_values': any(change['values_changed'] for change in facts),
        'fact_sources': any(change['sources_changed'] for change in facts),
    }
    requires_recheck = any(dependencies.values())
    semantic = baseline.get('semantic') or {}
    items = []
    for group, field in (('retained', 'findings'), ('withheld', 'withheld_findings')):
        for candidate in semantic.get(field, []):
            mappings = [_map_evidence(item, before['manuscript']['paragraphs'], after['manuscript']['paragraphs'])
                        for item in _evidence_for(candidate)]
            state = max((item['status'] for item in mappings), key=STATUSES.index)
            items.append({'candidate_id': candidate['id'], 'title': candidate.get('title', ''),
                          'basis': candidate.get('basis'), 'assessment': candidate.get('assessment', 'unassessed'),
                          'assessment_reason': candidate.get('assessment_reason'),
                          'source_group': group, 'status': state,
                          'prior_decisions': deepcopy([event for event in baseline.get('triage', [])
                                                      if event['candidate_id'] == candidate['id']]),
                          'fact_ids': deepcopy(candidate.get('fact_ids', [])),
                          'referenced_facts_changed': [change['fact_id'] for change in facts
                                                       if change['fact_id'] in candidate.get('fact_ids', [])],
                          'requires_recheck': requires_recheck, 'evidence': mappings})
    result = {'schema_version': SCHEMA_VERSION,
              'baseline_hash': digest(baseline),
              'baseline_input_hash': baseline['review']['input_hash'],
              'target_input_hash': current['review']['input_hash'],
              'target_context_hash': digest(_context(current)),
              'dependencies_changed': dependencies, 'fact_changes': facts,
              'scope': {'baseline': deepcopy(before.get('review_scope')),
                        'target': deepcopy(after.get('review_scope')),
                        'omitted_pages_remain_unknown': bool((before.get('review_scope') or {}).get('omitted_pages')
                                                             or (after.get('review_scope') or {}).get('omitted_pages'))},
              'summary': {'total': len(items), 'retained': sum(item['source_group'] == 'retained' for item in items),
                          'withheld': sum(item['source_group'] == 'withheld' for item in items),
                          'requires_recheck': sum(item['requires_recheck'] for item in items),
                          **{state: sum(item['status'] == state for item in items) for state in STATUSES}},
              'items': items,
              'boundary': '仅描述历史引文与当前材料的精确文本及依赖关系。原文保留不证明旧意见仍成立，删除不代表问题解决；未覆盖页仍未知。历史处置不迁移为新稿结论，不自动关闭任何工单。'}
    result['report_hash'] = digest(result)
    return result


def compute_revision(baseline, current):
    """Validate both independent snapshots, then produce a reproducible report."""
    return _compute_validated(_validated_base(baseline), _validated_base(current))


def validate_revision(revision, current):
    """Recompute every field; a caller-generated hash cannot bless forged states."""
    if not isinstance(revision, dict) or set(revision) != {'baseline', 'report'}:
        raise ValueError('revision必须仅包含baseline和report')
    baseline = _validated_base(revision['baseline'])
    current = _validated_base(current)
    report = revision['report']
    if report is not None:
        expected = _compute_validated(baseline, current)
        if not isinstance(report, dict) or digest(report) != digest(expected):
            raise ValueError('修订影响报告与基线或当前材料不一致，不能恢复')
        report = expected
    return {'baseline': baseline, 'report': report}
