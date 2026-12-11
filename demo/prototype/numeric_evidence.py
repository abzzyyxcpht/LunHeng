"""Read a page of the local numeric ledger underlying a checked review."""
from .claim_ledger import build_ledger
from .engine import digest, validate_input, verify_review


GROUPS = ('unresolved', 'typed', 'qualified', 'modifier', 'excluded')
PAGE_SIZE = 20


def numeric_evidence_page(document, expected_hash, group, offset=0):
    validate_input(document)
    return _page(document, expected_hash, group, offset, ())


def numeric_evidence_for_review(review, group, offset=0):
    """Open a signed ledger, including a role reused after unrelated material changed."""
    if not verify_review(review):
        raise ValueError('复审记录或事件链未通过校验。')
    role = next((r for r in review['roles'] if r['id'] == 'ledger'), None)
    if role is None:
        raise ValueError('本版审查没有数值底稿。')
    # Only hashes in this verified event chain can represent the original material
    # of a reused role. The current snapshot must still reproduce the entire ledger.
    previous = dict.fromkeys(event['input_hash'] for event in reversed(review['events'][:-1])
                             if isinstance(event.get('input_hash'), str) and len(event['input_hash']) == 64
                             and event['input_hash'] != review['input_hash'])
    return _page(review['input_snapshot'], role.get('ledger_hash'), group, offset, previous)


def _bound_ledger(document, expected_hash, previous):
    for legacy in (False, True):
        current = build_ledger(document, legacy_split_binding=legacy)
        if current['ledger_hash'] == expected_hash:
            return current, legacy
        if previous:
            payload = {k: v for k, v in current.items() if k != 'ledger_hash'}
            for original_hash in previous:
                payload['input_hash'] = original_hash
                if digest(payload) == expected_hash:
                    return {**payload, 'ledger_hash': expected_hash}, legacy
    raise ValueError('当前稿件重算的数值底稿与本版核查记录不一致，请重新核查。')


def _page(document, expected_hash, group, offset, previous):
    if group not in GROUPS or type(offset) is not int or offset < 0:
        raise ValueError('请选择有效的数值类别与起始位置。')
    if not isinstance(expected_hash, str) or len(expected_hash) != 64:
        raise ValueError('需要本版核查记录中的数值底稿校验值。')
    ledger, legacy = _bound_ledger(document, expected_hash, previous)
    items = ledger['excluded'] if group == 'excluded' else [
        item for item in ledger['mentions'] if item['status'] == group]
    paragraphs = {p['id']: p['text'] for p in document['manuscript'].get('paragraphs', [])}
    rows = []
    for item in items[offset:offset + PAGE_SIZE]:
        pid = item.get('paragraph_id')
        row = {key: item.get(key) for key in ('role', 'metric', 'split', 'reason')}
        if pid is None:
            row.update(source='records', ref=item['ref'], quote=item['printed'])
        else:
            span = item if group == 'excluded' else item['span']
            start, end = span['start'], span['end']
            text = paragraphs[pid]
            row.update(source=item.get('source') or 'prose', paragraph_id=pid, start=start, end=end,
                       quote=text[start:end], before=text[max(0, start - 32):start], after=text[end:end + 32])
            if item.get('source_location'):
                row['source_location'] = item['source_location']
        rows.append(row)
    return {'ledger_hash': ledger['ledger_hash'], 'bound_input_hash': ledger['input_hash'],
            'legacy_split': legacy, 'group': group, 'offset': offset, 'page_size': PAGE_SIZE,
            'total': len(items), 'rows': rows}
