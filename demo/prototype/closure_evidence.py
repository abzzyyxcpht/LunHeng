"""Present verifiable evidence around newly closed tickets in consecutive sealed reviews."""
from difflib import SequenceMatcher
from decimal import Decimal
import re

from .engine import verify_review
from .provenance import word_location
from .tables import numeric_cell, validate_table


MAX_EXCERPT = 600
TOKENS = re.compile(r'\d+(?:[,.]\d+)*[%％]?|[A-Za-z]+(?:[-\x27][A-Za-z]+)*|\s+|.', re.S)
FIELDS = {'experiment.train_ids': '训练集清单', 'experiment.test_rows': '测试逐行记录',
          'experiment.reported_accuracy': '报告准确率', 'experiment.reported_accuracy_decimals': '报告百分数小数位',
          'experiment.sites': '样本来源站点', 'manuscript.claim_scope': '主张适用范围'}


def _material(review):
    return {'version': review['version'], 'input_hash': review['input_hash'],
            'chain_head': review['integrity']['chain_head']}


def _point(kind, ref, text, location, start=None, end=None):
    return {'kind': kind, 'ref': ref, 'text': text, 'location': location, 'start': start, 'end': end}


def _location(paragraph, start=None, end=None, origin=None):
    locator = origin or paragraph.get('locator') or {}
    word = word_location(paragraph, start, end)
    if word:
        return word
    if locator.get('kind') == 'pdf-extracted-text':
        return f"PDF 第 {paragraph.get('page')} 页 · {paragraph['id']}"
    if locator.get('line_start') is not None:
        first, last = locator['line_start'], locator.get('line_end', locator['line_start'])
        source = f"{locator['source_path']} · " if locator.get('source_path') else ''
        return f"{source}源文件第 {first if first == last else f'{first}–{last}'} 行 · {paragraph['id']}"
    return f"稿件段落 {paragraph['id']}"


def _excerpt(p, start, end, kind='paragraph', note='', origin=None):
    return _point(kind, p['id'], p['text'][start:end], _location(p, start, end, origin) + note, start, end)


def _changes(a, b):
    left, right = list(TOKENS.finditer(a)), list(TOKENS.finditer(b))
    # Token-level changes keep decimal values, percentages and inserted words readable.
    matcher = SequenceMatcher(None, [m[0] for m in left], [m[0] for m in right], autojunk=False)
    la, lb = [m.start() for m in left] + [len(a)], [m.start() for m in right] + [len(b)]
    return [{'before_start': la[i], 'before_end': la[j], 'after_start': lb[k], 'after_end': lb[l]}
            for op, i, j, k, l in matcher.get_opcodes() if op != 'equal']


def _row(label, before=None, after=None, status=None):
    if status is None:
        status = 'unchanged' if before['text'] == after['text'] else 'changed'
    return {'label': label, 'status': status, 'before': before, 'after': after, 'shared_with': [],
            'changes': _changes(before['text'], after['text']) if status == 'changed' else []}


def matches_source_span(anchor, paragraph):
    """Check the recorded quote and its context against the same source paragraph."""
    if anchor.get('paragraph_id') != paragraph['id'] or anchor.get('ref') != paragraph['id']:
        return False
    text = paragraph['text']
    a, b = anchor.get('start'), anchor.get('end')
    c, d = anchor.get('context_start'), anchor.get('context_end')
    return (all(type(i) is int for i in (a, b, c, d)) and 0 <= c <= a < b <= d <= len(text)
            and text[a:b] == anchor.get('quote') and text[c:d] == anchor.get('context_quote'))


def _prose_matches(paragraphs, source, framed):
    # Never identify a rewritten paragraph by an ordinal or its ID. A changed
    # passage needs two distinctive, unchanged boundaries, unique on both sides.
    left, right = source[:20], source[-20:]
    pattern = (re.compile(re.escape(left) + '.{0,' + str(MAX_EXCERPT - 40) + '}' + re.escape(right), re.S)
               if framed else re.compile(re.escape(source)))
    hits = []
    for p in paragraphs:
        if p.get('kind') in ('table', 'heading', 'code', 'reference'):
            continue
        text = p['text']
        pos = 0
        while match := pattern.search(text, pos):
            start, end = match.span()
            # Multiple possible closing boundaries at the same opening are ambiguous too.
            if framed and text.find(right, start + len(left), end - 1) != -1:
                return [None, None]
            hits.append((p, start, end))
            if len(hits) > 1:
                return hits
            pos = start + 1
    return hits


def _numeric_edit_row(anchor, p, old, new, prior):
    """Match one changed numeric token when the rest of the whole paragraph is identical."""
    number = r'\d+(?:[.,]\d+)*'
    if not re.fullmatch(number, anchor['quote']) or len(p['text']) > MAX_EXCERPT:
        return None
    left, right = p['text'][:anchor['start']], p['text'][anchor['end']:]
    if sum(char.isalpha() for char in left + right) < 8:
        return None
    pattern = re.compile(re.escape(left) + number + re.escape(right))
    for paragraphs in (old, new):
        matches = [q for q in paragraphs if q.get('kind') == p.get('kind') and pattern.fullmatch(q['text'])]
        if len(matches) > 1:
            return _row(anchor['label'], prior, status='ambiguous')
        if not matches:
            return None
    revised = matches[0]
    end = anchor['context_end'] + len(revised['text']) - len(p['text'])
    return _row(anchor['label'], prior, _excerpt(revised, anchor['context_start'], end))


def _prose_row(anchor, p, old, new):
    label = anchor['label']
    if anchor['kind'] == 'span':
        a, b = anchor['context_start'], anchor['context_end']
        if b - a > MAX_EXCERPT:
            return _row(label, status='unmatched')
    else:
        a, b = 0, min(MAX_EXCERPT, len(p['text']))
    prior = _excerpt(p, a, b)
    if anchor['kind'] == 'paragraph' and b < len(p['text']):
        return _row(label, prior, status='unmatched')
    s = prior['text']
    if not s.strip():
        return _row(label, prior, status='missing')
    # Short passages can match verbatim. Substantial, letter-bearing edges allow
    # a local edit between them without guessing from text similarity.
    framed = len(s) >= 50 and all(sum(ch.isalpha() for ch in edge) >= 5 for edge in (s[:20], s[-20:]))
    for candidates in (old, new):
        hits = _prose_matches(candidates, s, framed)
        if len(hits) > 1:
            return _row(label, prior, status='ambiguous')
        if not hits:
            if candidates is new and anchor['kind'] == 'span':
                numeric_edit = _numeric_edit_row(anchor, p, old, new, prior)
                if numeric_edit is not None:
                    return numeric_edit
            return _row(label, prior, status='unmatched' if any(q['id'] == p['id'] for q in candidates) else 'missing')
        if candidates is old and (hits[0][0]['id'], hits[0][1], hits[0][2]) != (p['id'], a, b):
            return _row(label, prior, status='unmatched')
    q, c, d = hits[0]
    return _row(label, prior, _excerpt(q, c, d))


def _table_key(p):
    t = p['table']
    return ('label', t['label']) if t.get('label') else ('caption', t.get('caption') or '')


class _Snapshot:
    """Indexes live for one comparison. Each referenced table is validated and indexed once."""
    def __init__(self, document):
        self.document = document
        self.paragraphs = document['manuscript'].get('paragraphs', [])
        self.by_id = {p['id']: p for p in self.paragraphs}
        self.tables = {}
        self.grids = {}
        for p in self.paragraphs:
            if p.get('kind') == 'table':
                self.tables.setdefault(_table_key(p), []).append(p)

    def grid(self, p):
        if p['id'] in self.grids:
            return self.grids[p['id']]
        validate_table(p)
        t, text = p['table'], p['text']
        grid = t['cells']
        def names(offsets):
            return tuple(text[a:b] for a, b in dict.fromkeys(tuple(pos) for pos in offsets) if b > a)
        headers = [names(row[c] for row in grid[:t['header_rows']]) for c in range(len(grid[0]))]
        by_span, by_coordinate = {}, {}
        for row_index, cells in enumerate(grid[t['header_rows']:], start=t['header_rows']):
            key = names(cells[:t['label_columns']])
            for c in range(t['label_columns'], len(cells)):
                a, b = cells[c]
                if b <= a:
                    continue
                coord = (key, headers[c])
                origins = t.get('source_cells') or []
                origin = origins[row_index][c] if origins else None
                by_coordinate.setdefault(coord, []).append((a, b, origin))
                # The signed ledger anchors the printed quantity within its cell.
                # Preserve multiplicity for merged cells or duplicate coordinates.
                match = numeric_cell(text[a:b])
                if match:
                    span = a + match.start('m'), a + match.end('m')
                    by_span.setdefault(span, []).append((coord, a, b, origin))
        self.grids[p['id']] = by_span, by_coordinate
        return self.grids[p['id']]


def _table_row(anchor, p, old, new):
    label = anchor['label']
    cells = old.grid(p)[0].get((anchor['start'], anchor['end']), [])
    if len(cells) != 1:
        return _row(label, status='ambiguous' if cells else 'unmatched')
    (row, column), a, b, origin = cells[0]
    key = _table_key(p)
    note = ' · ' + ' / '.join(row) + ' · ' + ' / '.join(column)
    prior = _excerpt(p, a, b, 'table', note, origin)
    if not key[1] or not row or not column or b - a > MAX_EXCERPT:
        return _row(label, prior if b - a <= MAX_EXCERPT else None, status='unmatched')
    for snapshot in (old, new):
        matching = snapshot.tables.get(key, [])
        if len(matching) != 1:
            return _row(label, prior, status='ambiguous' if matching else 'missing')
        q = matching[0]
        hits = snapshot.grid(q)[1].get((row, column), [])
        if len(hits) != 1:
            return _row(label, prior, status='ambiguous' if hits else 'missing')
    u, v, revised_origin = hits[0]
    if v - u > MAX_EXCERPT:
        return _row(label, prior, status='unmatched')
    return _row(label, prior, _excerpt(q, u, v, 'table', note, revised_origin))


def _few(values):
    return '、'.join(str(s)[:64] for s in values[:4]) + (f' 等 {len(values)} 项' if len(values) > 4 else '')


def _field_row(ref, old, new, ticket_id):
    group, name = ref.split('.')
    label = FIELDS[ref]
    values = [doc[group].get(name) for doc in (old, new)]
    def describe(v, other, doc):
        if v is None:
            return '未提供'
        if name == 'train_ids':
            added = sorted(set(v) - set(other or []))
            if ticket_id == 'data.leakage':
                overlap = sorted(set(v) & {r['id'] for r in doc['experiment'].get('test_rows', [])})
                return f'{len(v)} 条训练记录，训练与测试重叠 {len(overlap)} 条' + (' · ' + _few(overlap) if overlap else '')
            return f'{len(v)} 条' + (' · 仅本版含 ' + _few(added) if added else '')
        if name == 'test_rows':
            by_id = {r['id']: (r['y_true'], r['y_pred']) for r in other or []}
            diff = sorted((r for r in v if (r['y_true'], r['y_pred']) != by_id.get(r['id'])), key=lambda r: r['id'])
            correct = sum(r['y_true'] == r['y_pred'] for r in v)
            details = [f"{r['id'][:48]}（实际 {r['y_true']}，预测 {r['y_pred']}）" for r in diff]
            return f'{correct}/{len(v)} 条预测正确' + (' · 差异记录 ' + _few(details) if details else '')
        if name == 'sites':
            added = sorted(set(v) - set(other or []))
            if added:
                return f'{len(v)} 个来源 · 仅本版含 ' + _few(added)
            return _few(sorted(v)) if v else '无来源站点'
        if name == 'reported_accuracy':
            number = format(Decimal(str(v)).scaleb(2), 'f')
            return (number.rstrip('0').rstrip('.') if '.' in number else number) + '%'
        if name == 'claim_scope':
            return {'local': '本地范围', 'global': '全局范围', 'unspecified': '未说明范围'}[v]
        return str(v)
    a, b = values
    return _row(label, _point('field', ref, describe(a, b, old), label),
                _point('field', ref, describe(b, a, new), label))


def _reference_row(anchor, old, new):
    label = anchor['label']
    original = next((r for r in old.get('references', []) if r['id'] == anchor['ref']), None)
    if original is None:
        return _row(label, status='missing')
    key = 'doi' if original.get('doi') else 'title'
    def point(r):
        text = ' · '.join(str(r[k]) for k in ('title','doi','excerpt') if r.get(k))
        return _point('reference', r['id'], text, '引用 ' + r['id']) if len(text) <= MAX_EXCERPT else None
    before = point(original)
    if not original.get(key):
        return _row(label, before, status='unmatched')
    for document in (old, new):
        hits = [r for r in document.get('references', []) if r.get(key) == original[key]]
        if len(hits) != 1:
            return _row(label, before, status='ambiguous' if hits else 'missing')
    after = point(hits[0])
    return _row(label, before, after, None if before and after else 'unmatched')


def _ticket(old_issue, old, new):
    old_doc, new_doc = old.document, new.document
    fields, rows = [], []
    for anchor in old_issue['anchors']:
        kind, ref = anchor['kind'], anchor['ref']
        if kind in ('data', 'table', 'records') and ref in FIELDS:
            fields.append(ref)
        elif kind == 'reference':
            rows.append(_reference_row(anchor, old_doc, new_doc))
        elif kind in ('span', 'paragraph'):
            p = old.by_id.get(ref)
            if p is None or kind == 'span' and not matches_source_span(anchor, p):
                rows.append(_row(anchor['label'], status='unmatched'))
            elif p.get('kind') == 'table' and kind == 'span':
                rows.append(_table_row(anchor, p, old, new))
            else:
                rows.append(_prose_row(anchor, p, old.paragraphs, new.paragraphs))
    if old_issue['id'] == 'scope.generalization':
        fields.append('manuscript.claim_scope')
    if old_issue['id'] == 'statistics.accuracy' and any(
            'reported_accuracy_decimals' in d['experiment'] for d in (old_doc, new_doc)):
        fields.append('experiment.reported_accuracy_decimals')
    for ref in dict.fromkeys(fields):
        rows.append(_field_row(ref, old_doc, new_doc, old_issue['id']))
    return sorted(rows, key=lambda row: row['status'] != 'changed')


def build_closure_evidence(review, history):
    """Project the directly linked previous snapshot and current clear checks; never reseal them."""
    if not verify_review(review) or not isinstance(history, list):
        raise ValueError('复核记录或历史数组未通过校验。')
    out = {'status': 'no_closures', 'before': None, 'after': _material(review), 'items': []}
    closed = (review.get('rebuttal') or {}).get('closed_ids', [])
    if not isinstance(closed, list) or any(not isinstance(i, str) for i in closed) or len(set(closed)) != len(closed):
        raise ValueError('本轮关闭工单清单无效。')
    if not closed:
        return out
    if review['version'] < 2 or len(review['events']) < 2 or review['events'][-1].get('action') != 'targeted-re-review':
        raise ValueError('关闭工单须有已签发的定向复核事件。')
    head = review['events'][-1]['previous_hash']
    candidates = [r for r in history if isinstance(r, dict) and r.get('version') == review['version'] - 1
                  and isinstance(r.get('integrity'), dict) and r['integrity'].get('chain_head') == head]
    previous = None
    for r in candidates:
        if not verify_review(r) or r['events'] != review['events'][:-1]:
            raise ValueError('前版审查与本版的签发事件链不一致。')
        previous = r
    out.update(status='available' if previous else 'missing_previous', before=_material(previous) if previous else None)
    current = {f['id']: f for f in review['findings']}
    roles = {r['id']: r for r in review['roles']}
    prior = {f['id']: f for r in previous['roles'] for f in r['findings']} if previous else {}
    old_snapshot = _Snapshot(previous['input_snapshot']) if previous else None
    new_snapshot = _Snapshot(review['input_snapshot']) if previous else None
    for ident in closed:
        f = current.get(ident)
        if not f or f['status'] != 'resolved' or roles[f['role']]['checks'].get(ident) != 'clear':
            raise ValueError('关闭清单与本版工单及角色检查不一致。')
        old = prior.get(ident)
        rows = []
        if old and old['role'] == f['role'] and old['status'] in ('confirmed', 'unverified'):
            rows = _ticket(old, old_snapshot, new_snapshot)
        states = {r['status'] for r in rows}
        known = states & {'changed','unchanged'}
        status = 'unavailable' if not known else ('partial' if states - known else
                  ('changed' if 'changed' in known else 'unchanged'))
        out['items'].append({'id': ident, 'title': f['title'], 'status': status, 'evidence': rows})
    # Shared source means the same pair of material locations and the same edit.
    # Matching printed values alone must never link two tickets.
    shared = {}
    for item in out['items']:
        for row in item['evidence']:
            if row['status'] == 'changed' and row['before']['kind'] in ('paragraph', 'table'):
                key = tuple((p['kind'], p['ref'], p['start'], p['end'], p['text']) for p in (row['before'], row['after']))
                shared.setdefault(key, []).append((item['id'], row))
    for group in shared.values():
        ids = list(dict.fromkeys(ident for ident, row in group))
        for ident, row in group:
            row['shared_with'] = [i for i in ids if i != ident]
    return out
