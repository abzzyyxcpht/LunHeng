"""Bounded, local lookup of content in saved research workspaces."""
def _fields(saved):
    review = saved['review']
    material = review['input_snapshot']
    for item in review.get('findings', []):
        yield 'finding', item['id'], item['title'], (item['id'], item.get('detail'), item.get('action'), item.get('resolution'))
    for item in material['manuscript'].get('paragraphs', []):
        yield 'paragraph', item['id'], '原稿 §' + item['id'], (item.get('text'), (item.get('locator') or {}).get('source_path'))
    for item in material.get('references', []):
        yield 'reference', item['id'], item.get('title') or item['id'], (item.get('doi'), item.get('provenance'), item.get('access'))
    for record in reversed(saved.get('history', [])):
        version = str(record['version'])
        # A workspace may contain several independent v1 reviews.
        record_id = record['integrity']['chain_head']
        response = (record.get('rebuttal') or {}).get('response')
        if response:
            yield 'reply', record_id, '作者回应 · v' + version, (response,)
        last = (record.get('events') or [{}])[-1]
        yield 'audit', record_id, '审计记录 · v' + version, (record.get('input_hash'), last.get('action'), last.get('hash'), last.get('result_hash'), last.get('timestamp'))
    for item in saved.get('triage', []):
        yield 'decision', str(item['sequence']), '作者处置 · ' + item['candidate_id'], (item.get('note'), item.get('hash'))


def search_archives(store, data):
    if set(data) - {'query', 'before'}:
        raise ValueError('档案检索仅接受关键词与分页游标')
    query = data.get('query')
    before = data.get('before')
    if not isinstance(query, str) or not 1 <= len(query.strip()) <= 200:
        raise ValueError('请输入 1 至 200 字的档案关键词')
    if before is not None and (type(before) is not int or not 1 <= before <= 2**53 - 1):
        raise ValueError('档案分页游标无效')
    needle = query.strip().lower()
    # Count records by insertion cursor, so saving another copy cannot move a
    # subsequent page. Read payloads one by one. A single snapshot can be 4 MiB.
    rows = store.archive_page(before)
    matches = []
    unreadable = 0
    for _, sid, title, version in rows[:8]:
        try:
            saved = store.get(sid)
            if saved is None:
                continue  # Removed between the metadata and payload reads.
            for kind, key, label, values in _fields(saved):
                for value in (label, *values):
                    if not isinstance(value, str):
                        continue
                    at = value.lower().find(needle)
                    if at < 0:
                        continue
                    start = max(0, at - 24)
                    stop = min(len(value), at + len(needle) + 60)
                    matches.append({'id': sid, 'title': title, 'version': version, 'kind': kind,
                                    'key': str(key), 'label': label[:200],
                                    'excerpt': ('…' if start else '') + value[start:stop] + ('…' if stop < len(value) else '')})
                    break
                else:
                    continue
                break  # One first matching location per archived manuscript.
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
            unreadable += 1
    return {'matches': matches, 'checked': min(8, len(rows)), 'unreadable': unreadable,
            'before': rows[7][0] if len(rows) > 8 else None}
