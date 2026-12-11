"""Deterministic consistency rules over the claim ledger.

Each rule compares only mentions the ledger could type and reports what the
program can establish. A ``confirmed`` finding needs two mentions that the
wording ties to the same quantity (same role, metric and split) whose printed
precision intervals do not overlap. Whatever the wording leaves open is
either not compared (another named dataset, a condition stated between the
two numbers) or reported as ``unverified`` (a split inferred from the
paragraph or the document, two paragraphs with no named dataset). No rule
decides which number is right or whether the reported study was run.

No model and no network. The result has the shape of ``engine.audit_role``,
so it can join a review without special handling; its span anchors can be
re-checked with ``verify_ledger_result``.
"""
from __future__ import annotations

import re
from decimal import Decimal
from fractions import Fraction

from .claim_ledger import build_ledger, name_tokens, span_anchor, verify_span_anchors
from .engine import compare_reported_accuracy, digest, issue
from .json_values import transport_numbers

ROLE = 'ledger'
NAME = '数值一致性审查员'
METHOD = 'deterministic-claim-ledger'
MAX_GROUP = 12
NEAR_CHARS = 400
# Split evidence the rules treat as direct: named next to the number, or recomputed from records.
DIRECT = ('adjacent', 'records')
QUANTITIES = ('metric_value', 'sample_count', 'correct_count')
METRIC_LABELS = {'accuracy': '准确率', 'error_rate': '错误率', 'precision': '精确率', 'recall': '召回率', 'f1': 'F1',
                 'auc': 'AUC', 'bleu': 'BLEU', 'rouge': 'ROUGE', 'perplexity': '困惑度', 'miou': 'mIoU',
                 'dice': 'Dice', 'map': 'mAP', 'loss': '损失'}
SPLIT_LABELS = {'train': '训练集', 'validation': '验证集', 'test': '测试集', 'total': '全部样本'}
COUNT_LABELS = {'sample_count': '样本量', 'correct_count': '正确数'}
COUNT_KEYS = {'sample_count': 'sample', 'correct_count': 'correct'}
CONDITION = re.compile(
    r'(?<![A-Za-z])(?:without|w/o|with\s+no|no\s+longer|except|excluding|only|when|if|unless|otherwise|whereas|while|'
    r'although|though|but|however|instead|unlike|compared|baseline|ablat\w*|variant|after|before|once|until|following|'
    r'upon|absence|presence|more|additional|extra|further|newly|later|then|next|remaining|rest|other|another|second|'
    r'third|also|each|per|every|subset|fraction|portion|valid|filtered|removed|discarded|dropped|setting|scenario|'
    r'regime|condition|configuration|low-resource|few-shot|zero-shot'
    r'|但是|但|然而|不过|如果|当|之后|之前|没有|不使用|去除|剔除|消融|基线|另外|其他|其余|剩余|其中|每种|每个'
    r'|有效|过滤|少量|低资源|设置|场景|不同|另一)(?![A-Za-z])', re.I)
NOT_SIGNIFICANT = re.compile(
    r'(?:\b(?:not|non-?|never|neither)\s+(?:statistically\s+)?significant|did\s+not\s+(?:reach|meet|exceed|pass)|'
    r'fails?\s+to\s+(?:reach|meet|pass)|不显著|未达到|未通过|没有显著|不具统计显著性)', re.I)
SIGNIFICANT = re.compile(r'(?:statistically\s+)?significant|显著', re.I)
EXHAUSTIVE = re.compile(
    r'(?:split|divid|partition|allocat)(?:ed|ing|s|es)?\s+(?:the\s+\w+\s+)?into|compris|consists?\s+of|分成|划分为|划分成|拆分为|'
    r'分为|互斥|穷尽', re.I)
SEEDS = re.compile(r'(\d+)\s+(?:random\s+|independent\s+)?(?:seeds|runs)', re.I)
LIMITATIONS = [
    '规则只比较账本能够读出角色、指标与数据划分的数字；读不出或带限定词的数字不比较，因此“没有发现”不表示全文数值一致。',
    '确认的冲突只说明两处数值按各自打印精度不能相容，不判断哪一处正确，也不验证任何数值的真实性。',
    '数据划分名没有紧邻数字时，冲突只记为待核实；两处的划分都靠推断时根本不比较。样本量只在两处都紧邻划分名时比较。',
    '显著性规则只核对正文给出的 p 值、阈值与“显著”措辞三者的方向是否相容，不重新计算 p 值，不评价阈值或检验的选择。',
    '样本量之和规则需要正文给出总数；没有“划分为”一类措辞时只记为待核实，因为可能存在未列出的划分。',
    '作者已填写报告准确率、且正文数值与之相同时，由统计复核员开单，本规则不重复开单。',
    '表格单元格只与指同一方法（或数据集）、同一指标、同一划分的数值比较：正文须在数字左侧点名该行的方法名，'
    '或用“我们/本文/our”指代标注为 ours 的行；对比对象（over/than/vs 之后的名字）不算。两处的数据集名不同、'
    '或同一方法在多个数据集的表中都有数值而正文未点名数据集时不比较。',
    '表格单元格的单位取自单元格、列头或表题中的百分号；准确率、F1 等上限为 1 的指标若印作 1 到 100 之间的数，'
    '按百分数读取，并在证据中注明单位来源。',
]
TABLE_DIRECT = ('adjacent', 'records', 'table_header')
SELF_REFERENCE = re.compile(r'(?<![A-Za-z])(?:our|ours|we|proposed)(?![A-Za-z])|本文|我们|所提', re.I)
OBJECT_CUE = re.compile(r'(?:\b(?:over|than|vs\.?|versus|against|outperform(?:s|ed|ing)?|beat(?:s|ing)?|surpass(?:es|ed|ing)?|'
                        r'compared\s+(?:to|with)|relative\s+to|unlike)|优于|超过|相比|对比|较)\s*(?:the\s+|a\s+|an\s+)?$', re.I)


def _centre(mention):
    """Printed value as an exact centre plus half of its last printed unit."""
    centre = Fraction(mention['printed']) * mention['scale']
    return centre, Fraction(1, 2 * 10 ** mention['decimals']) * mention['scale']


def _percent(mention):
    """Centre and tolerance in percent units; None when the unit is not stated."""
    centre, tolerance = _centre(mention)
    if mention['unit'] == 'percent':
        return centre, tolerance
    return (centre * 100, tolerance * 100) if mention['unit'] == 'ratio' else None


def _exact(mention):
    """Integer value of a count printed exactly, else None."""
    value = Fraction(mention['printed'])
    return int(value) if value.denominator == 1 and mention['scale'] == 1 else None


def _overlaps(a, b):
    return abs(a[0] - b[0]) <= a[1] + b[1]


def _before(mention, texts):
    if mention['span'] is None:
        return ''
    text = texts[mention['paragraph_id']]
    return text[mention['context']['sentence_start']:mention['span']['start']][-120:]


def _wording(a, b, texts):
    """Text that governs both mentions: the sentence before each and what lies between."""
    first, second = a, b
    if a['span'] and b['span'] and a['paragraph_id'] == b['paragraph_id'] and a['span']['start'] > b['span']['start']:
        first, second = b, a
    between = ''
    if first['span'] and second['span'] and first['paragraph_id'] == second['paragraph_id']:
        between = texts[first['paragraph_id']][first['span']['end']:second['span']['start']][:300]
    return ' '.join((_before(first, texts), between, _before(second, texts)))


def _seeds(mention):
    if not mention['context']:
        return None
    match = SEEDS.search(mention['context']['quote'] or '')
    return match.group(1) if match else None


def _modifiers_differ(a, b):
    """One side reports spread or a repetition count the other side does not."""
    return bool(a['uncertainty']) != bool(b['uncertainty']) or _seeds(a) != _seeds(b)


def _pair_status(a, b, texts):
    """Status for two mentions of one quantity, plus why a pair was not compared or not confirmed."""
    first = _percent(a) if a['role'] == 'metric_value' else _centre(a)
    second = _percent(b) if a['role'] == 'metric_value' else _centre(b)
    if first is None or second is None:
        return None, 'unit_not_stated', ''
    if a['role'] == 'metric_value' and a['entity'] != b['entity']:
        return None, 'named_dataset_differs', ''
    if CONDITION.search(_wording(a, b, texts)):
        return None, 'condition_stated', ''
    if _overlaps(first, second):
        return None, 'consistent', ''
    direct = [source in DIRECT for source in (a['split_source'], b['split_source'])]
    if not any(direct):
        return None, 'split_inferred_on_both', ''
    if a['role'] != 'metric_value' and not all(direct):
        return None, 'split_not_adjacent', ''
    same_place = bool(a['span'] and b['span'] and a['paragraph_id'] == b['paragraph_id']
                      and abs(a['span']['start'] - b['span']['start']) <= NEAR_CHARS)
    certain = all(direct) and (same_place or a['entity'] is not None or a['role'] != 'metric_value')
    if not certain:
        return 'unverified', None, '至少一处没有紧邻的数据划分名，两处是否指同一实验设置需人工核对。'
    if _modifiers_differ(a, b):
        return 'unverified', None, '一处给出了波动范围或重复次数，另一处没有；均值是否可比需人工核对。'
    return 'confirmed', None, ''


def _where(mention):
    if mention['span'] is None:
        return f"实验记录 {mention['ref']}"
    table = mention.get('table')
    if table:
        row = f"「{table['row_label']}」行" if table['row_label'] else f"第 {table['row']} 行"
        column = f"「{table['header']}」列" if table['header'] else f"第 {table['column']} 列"
        return f"表 {table['number']}{row}{column}"
    return f"§{mention['paragraph_id']} 第 {mention['context']['index']} 句"


def _excerpt(mention, texts):
    if mention['span'] is None:
        return '由程序按上传的逐行记录重算'
    table = mention.get('table')
    if table:
        unit = {'caption': '；单位取自表题', 'bounded_metric': '；单位按上限为 1 的指标读作百分数'}.get(table['unit_from'], '')
        return f"{mention['context']['quote']}（列头：{table['header'] or '无'}{unit}）"
    text, span, context = texts[mention['paragraph_id']], mention['span'], mention['context']
    start, end = max(context['sentence_start'], span['start'] - 60), min(context['sentence_end'], span['end'] + 60)
    return ('…' if start > context['sentence_start'] else '') + text[start:end] + ('…' if end < context['sentence_end'] else '')


def _shown(mention):
    return mention['printed'] + ('%' if mention['unit'] == 'percent' else '')


def _anchor(mention):
    if mention['span'] is None:
        return {'kind': 'table', 'ref': mention['ref'], 'label': '实验逐行记录（程序重算）'}
    return span_anchor(mention)


def _evidence(tag, mention, texts):
    return [{'label': f'{tag} 位置', 'value': _where(mention)},
            {'label': f'{tag} 原文', 'value': _excerpt(mention, texts)},
            {'label': f'{tag} 数值', 'value': _shown(mention)}]


def _record(ident, status, severity, title, detail, mentions, evidence, action):
    anchors = [_anchor(m) for m in mentions]
    return issue(ident, ROLE, status, severity, title, detail, anchors, evidence, action)


def _conflict(ident, a, b, status, note, texts):
    if a['role'] == 'metric_value':
        label = METRIC_LABELS.get(a['metric'], a['metric'])
        where = f"（{SPLIT_LABELS[a['split']]}）" if a['split'] else ''
        title = '同一指标的两处数值对不上'
    else:
        label, where = f"{SPLIT_LABELS[a['split']]}的{COUNT_LABELS[a['role']]}", ''
        title = f"同一数据划分的{COUNT_LABELS[a['role']]}前后不一致"
    detail = (f"“{label}”{where}在{_where(a)}写作 {_shown(a)}，在{_where(b)}写作 {_shown(b)}；"
              '按两处各自的打印精度，取值区间不相交。'
              + (note or '程序只比较措辞指向同一对象、同一数据划分的数值，不判断哪一处正确。'))
    return _record(ident, status, 'high' if status == 'confirmed' else 'medium', title, detail, [a, b],
                   _evidence('甲', a, texts) + _evidence('乙', b, texts),
                   '核对两处数值与实验记录，统一正文、摘要和表格中的报告值；若两处指不同设置或不同子集，请在两处都写明。')


def _conflicts(typed, texts, skipped, experiment):
    """One ticket per quantity, named after the quantity so a later review can close it."""
    groups = {}
    for m in typed:
        if m['role'] in QUANTITIES:
            groups.setdefault((m['role'], m['metric'], m['split']), []).append(m)
    findings, checks = [], {}
    for key in sorted(groups, key=lambda k: int(groups[k][0]['id'][1:])):
        group = sorted(groups[key], key=lambda m: int(m['id'][1:]))[:MAX_GROUP]
        worst, compared = None, 0
        for i, a in enumerate(group):
            for b in group[i + 1:]:
                status, why, note = _pair_status(a, b, texts)
                compared += status is not None or why == 'consistent'
                if why:
                    skipped[why] = skipped.get(why, 0) + 1
                if status and (worst is None or status == 'confirmed'):
                    worst = (status, a, b, note)
        if not compared:
            continue
        role, metric, split = key
        ident = (f'ledger.metric_conflict.{metric}.{split}' if role == 'metric_value'
                 else f'ledger.count_conflict.{COUNT_KEYS[role]}.{split}')
        if worst:
            findings.append(_conflict(ident, worst[1], worst[2], worst[0], worst[3], texts))
        checks[ident] = worst[0] if worst else 'clear'
    return findings, checks


def _accuracy_compatible(k, n, acc):
    """engine.compare_reported_accuracy's rounding rule, applied in the mention's own unit."""
    if acc['unit'] == 'percent':
        return compare_reported_accuracy(k, n, float(Decimal(acc['printed']) / 100), acc['decimals'])['compatible']
    if acc['decimals'] >= 2:
        return compare_reported_accuracy(k, n, float(Decimal(acc['printed'])), acc['decimals'] - 2)['compatible']
    return abs(Fraction(100 * k, n) - Fraction(acc['printed']) * 100) <= Fraction(50, 10 ** acc['decimals'])


def _field_bound(acc, experiment):
    """True when the author-typed reported accuracy is the number this mention prints.

    The statistics role already compares that field with the rows, so the
    ledger does not open a second ticket for the same number.
    """
    reported = experiment.get('reported_accuracy') if isinstance(experiment, dict) else None
    if type(reported) not in (int, float):
        return False
    centre, tolerance = _percent(acc)
    decimals = experiment.get('reported_accuracy_decimals')
    slack = Fraction(1, 2 * 10 ** decimals) if type(decimals) is int else 0
    return abs(centre - Fraction(str(reported)) * 100) <= tolerance + slack


def _ratio(typed, texts, skipped, experiment):
    """Stated accuracy against the k and n the text or the records give for the same split."""
    findings, checks = [], {}
    for split in SPLIT_LABELS:
        sizes = {_exact(m) for m in typed if m['role'] == 'sample_count' and m['split'] == split} - {None}
        correct = {_exact(m) for m in typed if m['role'] == 'correct_count' and m['split'] == split} - {None}
        if len(sizes) != 1 or len(correct) != 1:
            continue
        n, k = next(iter(sizes)), next(iter(correct))
        size = next(m for m in typed if m['role'] == 'sample_count' and m['split'] == split and _exact(m) == n)
        hit = next(m for m in typed if m['role'] == 'correct_count' and m['split'] == split and _exact(m) == k)
        counts = [size, hit]
        ident = f'ledger.ratio.{split}'
        examined, wrong = 0, []
        for acc in typed:
            if (acc['role'] != 'metric_value' or acc['metric'] != 'accuracy' or acc['split'] != split
                    or _percent(acc) is None or _field_bound(acc, experiment)):
                continue
            if any(CONDITION.search(_wording(acc, m, texts)) for m in counts):
                skipped['ratio_condition_stated'] = skipped.get('ratio_condition_stated', 0) + 1
                continue
            examined += 1
            if not (k <= n and _accuracy_compatible(k, n, acc)):
                wrong.append(acc)
        if not examined:
            continue
        if not wrong:
            checks[ident] = 'clear'
            continue
        acc = wrong[0]
        ratio = f'{Decimal(100 * k) / Decimal(n):.2f}'.rstrip('0').rstrip('.')
        title = '正文准确率与“正确数 / 样本数”算出的值不相容'
        detail = (f"{SPLIT_LABELS[split]}给出 {k} 个正确、共 {n} 个样本，逐行比为 {ratio}%；"
                  f"{_where(acc)}写作 {_shown(acc)}。按该处打印精度，两个值不能相容。"
                  + ('此外正确数超过了样本数。' if k > n else '')
                  + '程序只核对这几个数之间的算术关系，不验证记录本身。')
        findings.append(_record(ident, 'confirmed', 'high', title, detail, [acc] + counts,
                                _evidence('正文', acc, texts) + _evidence('样本数', size, texts) + _evidence('正确数', hit, texts),
                                '以逐行记录为准重算准确率并改正正文；若记录不完整，请补全后再核对。'))
        checks[ident] = 'confirmed'
    return findings, checks


def _partition(typed, texts, skipped, experiment):
    """Do the named splits add up to the stated total?"""
    ident = 'ledger.partition'
    totals = [m for m in typed if m['role'] == 'sample_count' and m['split'] == 'total' and _exact(m) is not None]
    parts = {}
    for m in typed:
        value = _exact(m)
        if m['role'] == 'sample_count' and value is not None and m['split'] in ('train', 'validation', 'test'):
            parts.setdefault((m['split'], m['source']), {}).setdefault(value, m)
    named = {split: next(iter(values.values())) for (split, source), values in parts.items()
             if source == 'prose' and len(values) == 1}
    if {split for split, source in parts if source == 'records'} >= {'train', 'test'}:
        for (split, source), values in parts.items():
            if source == 'records' and len(values) == 1:
                named.setdefault(split, next(iter(values.values())))
    if not totals or len({_exact(m) for m in totals}) != 1 or len(named) < 2:
        return [], {}
    total = totals[0]
    used = [named[split] for split in ('train', 'validation', 'test') if split in named]
    if sum(_exact(m) for m in used) == _exact(total):
        return [], {ident: 'clear'}
    status = 'confirmed' if EXHAUSTIVE.search(texts[total['paragraph_id']]) else 'unverified'
    label = '、'.join(f"{SPLIT_LABELS[m['split']]} {_shown(m)}" for m in used)
    detail = (f"{label}，合计 {sum(_exact(m) for m in used)}；{_where(total)}称全部样本为 {_shown(total)}。"
              + ('该段措辞表明这些划分构成全部样本。' if status == 'confirmed'
                 else '无法确认是否还有未列出的划分，需人工核对。'))
    finding = _record(ident, status, 'high' if status == 'confirmed' else 'medium',
                      '各划分样本量之和与总数不一致', detail, [total] + used,
                      _evidence('总数', total, texts) + [item for m in used for item in _evidence(SPLIT_LABELS[m['split']], m, texts)],
                      '核对总数与各划分清单；若还有未列出的划分，请在正文写明。')
    return [finding], {ident: status}


def _significance(typed, texts, skipped, experiment):
    """Is the stated significance call compatible with the stated p value and threshold?"""
    findings, checks = [], {}
    paragraphs = {}
    for p in typed:
        if p['role'] == 'p_value' and p['exact'] and p['span'] is not None:
            paragraphs.setdefault(p['paragraph_id'], []).append(p)
    for pid, values in paragraphs.items():
        ident = f'ledger.significance.{pid}'
        thresholds = [m for m in typed if m['role'] == 'threshold' and m['paragraph_id'] == pid]
        evaluated, wrong = 0, []
        for p in values:
            sentence = texts[pid][p['context']['sentence_start']:p['context']['sentence_end']]
            # "not significant" also contains "significant": read the positive call only outside the negations.
            negative = bool(NOT_SIGNIFICANT.search(sentence))
            positive = bool(SIGNIFICANT.search(NOT_SIGNIFICANT.sub(' ', sentence)))
            if negative == positive:
                continue
            claim = positive
            pc, pt = _centre(p)
            for alpha in thresholds:
                if alpha['relation'] not in ('<', '<=', '≤', '>', '>=', '≥'):
                    continue
                evaluated += 1
                ac, at = _centre(alpha)
                below = alpha['relation'] in ('<', '<=', '≤')
                contradicted = ((pc - pt >= ac + at) if claim else (pc + pt < ac - at)) if below else \
                               ((pc + pt <= ac - at) if claim else (pc - pt > ac + at))
                if contradicted:
                    wrong.append((p, alpha, claim))
        if not evaluated:
            continue
        if not wrong:
            checks[ident] = 'clear'
            continue
        p, alpha, claim = wrong[0]
        op = {'<=': '≤', '>=': '≥'}.get(alpha['relation'], alpha['relation'])
        title = '显著性结论与给定的 p 值、阈值不相容'
        detail = (f"阈值写作 p {op} {_shown(alpha)}，{_where(p)}给出 p = {_shown(p)}，同句称结果"
                  f"{'显著' if claim else '不显著'}。按所给阈值，这个 p 值应当判为{'不显著' if claim else '显著'}；"
                  '程序只核对这三个数与结论的方向，不重新计算 p 值，也不评价阈值的选择。')
        findings.append(_record(ident, 'confirmed', 'high', title, detail, [p, alpha],
                                _evidence('p 值', p, texts) + _evidence('阈值', alpha, texts),
                                '核对 p 值、阈值与结论三者，改正写错的一处；若阈值有多个，请在结论旁写明所用阈值。'))
        checks[ident] = 'confirmed'
    return findings, checks


def _slug(text):
    slug = re.sub(r'[^a-z0-9]+', '-', (text or '').lower()).strip('-')[:40]
    return slug or 'x' + digest(text or '')[:8]


def _sentence(mention, texts):
    context = mention['context']
    return texts[mention['paragraph_id']][context['sentence_start']:context['sentence_end']]


def _prose_subject(mention, texts, aliases):
    """The table subject a prose number is about: the nearest name to its left that is not a comparison object.

    ``aliases`` maps each alias (lower case, 'ours' for self-reference) to its
    subject. Returns (subject, how) where how is 'named', 'self' or None.
    """
    text = texts[mention['paragraph_id']]
    context, start = mention['context'], mention['span']['start']
    left = text[context['sentence_start']:start]
    found = []
    for alias, subject in aliases.items():
        if alias == 'ours':
            hits = [(m.start(), m.end()) for m in SELF_REFERENCE.finditer(left)]
        else:
            hits = [(m.start(), m.end()) for m in
                    re.finditer(rf'(?<![A-Za-z0-9]){re.escape(alias)}(?![A-Za-z0-9])', left, re.I)]
        for a, b in hits:
            how = 'object' if OBJECT_CUE.search(left[max(0, a - 40):a]) else 'self' if alias == 'ours' else 'named'
            found.append((b, subject, how))
    if not found:
        return None, None
    nearest = max(end for end, _, _ in found)
    closest = {(subject, how) for end, subject, how in found if end == nearest}
    # The nearest name decides; when it is a comparison object the number is not tied to anyone.
    if len(closest) != 1 or next(iter(closest))[1] == 'object':
        return None, None
    return next(iter(closest))


def _datasets(mention, texts, known):
    """Known dataset names a prose number's sentence, or else its paragraph, mentions."""
    for text in (_sentence(mention, texts), texts[mention['paragraph_id']]):
        named = {name for name in known if re.search(rf'(?<![A-Za-z0-9]){re.escape(name)}(?![A-Za-z0-9])', text, re.I)}
        if named:
            return named
    return set()


def _table_wording(mention, texts):
    """Words that may state a condition: the row label and column header of a cell, the clause before a prose number."""
    if mention.get('table'):
        return f"{mention['table']['row_label']} {mention['table']['header']}"
    return _before(mention, texts)


def _value(mention):
    return _percent(mention) if mention['role'] == 'metric_value' else _centre(mention)


def _table_pair(cell, other, texts, other_datasets):
    """Status of a table cell against another mention already tied to the same subject.

    Returns (status, why, note) like ``_pair_status``; ``other_datasets`` is
    the dataset names the other side names (for a prose mention) or carries
    (for a cell).
    """
    first, second = _value(cell), _value(other)
    if first is None or second is None:
        return None, 'unit_not_stated', ''
    if CONDITION.search(f'{_table_wording(cell, texts)} {_table_wording(other, texts)}'):
        return None, 'condition_stated', ''
    names = set(cell['table']['names'])
    if cell['role'] == 'sample_count':
        # A count row is named after its dataset.
        names.add(cell['table']['subject'])
    if names and other_datasets and not names & other_datasets:
        return None, 'named_dataset_differs', ''
    if _overlaps(first, second):
        return None, 'consistent', ''
    direct = [m['split_source'] in TABLE_DIRECT for m in (cell, other)]
    if not any(direct):
        return None, 'split_inferred_on_both', ''
    if not all(direct):
        return 'unverified', None, '至少一处没有直接写明数据划分，两处是否指同一实验设置需人工核对。'
    if not (names & other_datasets or not names and not other_datasets):
        return 'unverified', None, '两处未都写明同一数据集名，是否指同一实验需人工核对。'
    if bool(cell['uncertainty']) != bool(other['uncertainty']):
        return 'unverified', None, '一处给出了波动范围，另一处没有；均值是否可比需人工核对。'
    return 'confirmed', None, ''


def _table_conflict_record(ident, status, a, b, note, texts):
    label = (METRIC_LABELS.get(a['metric'], a['metric']) if a['role'] == 'metric_value'
             else COUNT_LABELS[a['role']])
    split = SPLIT_LABELS.get(a['split'], a['split'])
    subject = a['table']['row_label'] if a.get('table') else ''
    source = '正文与表格' if b['source'] != 'table' else '两处表格'
    title = f'{source}报告的同一数值对不上'
    detail = (f"“{subject}”{split}的{label}在{_where(a)}写作 {_shown(a)}，在{_where(b)}写作 {_shown(b)}；"
              '按两处各自的打印精度，取值区间不相交。'
              + (note or '程序只比较指向同一方法或数据集、同一指标、同一划分的数值，不判断哪一处正确。'))
    return _record(ident, status, 'high' if status == 'confirmed' else 'medium', title, detail, [a, b],
                   _evidence('表格', a, texts) + _evidence('正文' if b['source'] != 'table' else '另一表格', b, texts),
                   '核对表格与正文（或两张表）的数值和实验记录，统一报告值；若两处指不同设置、数据集或子集，请在表题或正文写明。')


def _table_conflicts(cells, prose, texts, skipped):
    """Table cells against prose and against other tables, one ticket per subject and quantity."""
    groups = {}
    for cell in cells:
        if cell['role'] in QUANTITIES and cell['table']['subject']:
            groups.setdefault((cell['role'], cell['metric'], cell['split'], cell['table']['subject']), []).append(cell)
    findings, checks = [], {}
    for (role, metric, split, subject), members in sorted(groups.items(), key=lambda item: int(item[1][0]['id'][1:])):
        members = sorted(members, key=lambda m: int(m['id'][1:]))[:MAX_GROUP]
        # Every subject that has a number for this quantity, so a sentence can be tied to exactly one of them.
        aliases = {}
        for cell in cells:
            if (cell['role'], cell['metric'], cell['split']) == (role, metric, split) and cell['table']['subject']:
                for alias in cell['table']['aliases']:
                    aliases.setdefault(alias, set()).add(cell['table']['subject'])
        aliases = {alias: next(iter(subjects)) for alias, subjects in aliases.items() if len(subjects) == 1}
        known = {name for cell in cells for name in cell['table']['names']}
        contexts = {tuple(cell['table']['names']) for cell in members}
        pairs = []
        for i, a in enumerate(members):
            for b in members[i + 1:]:
                if a['paragraph_id'] == b['paragraph_id'] and a['table']['row'] == b['table']['row']:
                    continue
                # A count row is named after its dataset, on both sides.
                pairs.append((a, b, set(b['table']['names']) | ({subject} if role == 'sample_count' else set())))
        for other in prose:
            if (other['role'], other['metric'], other['split']) != (role, metric, split) or other['span'] is None:
                continue
            tied, how = _prose_subject(other, texts, aliases)
            if tied is None and role == 'sample_count':
                # A count row names a dataset; the paragraph may name it instead of the sentence.
                named = _datasets(other, texts, {alias for alias in aliases if alias != 'ours'})
                tied = aliases[next(iter(named))] if len(named) == 1 else None
            if tied != subject:
                continue
            datasets = _datasets(other, texts, known)
            if not datasets and len(contexts) > 1:
                skipped['dataset_ambiguous'] = skipped.get('dataset_ambiguous', 0) + 1
                continue
            # A sentence that names something no table knows ("On MNLI, ...") may be about another dataset.
            strangers = set(name_tokens(_sentence(other, texts))) - set(aliases) - known
            if not datasets and strangers and any(cell['table']['names'] for cell in members):
                skipped['named_dataset_differs'] = skipped.get('named_dataset_differs', 0) + 1
                continue
            for cell in members:
                pairs.append((cell, other, datasets))
        worst, compared = None, 0
        for a, b, datasets in pairs:
            status, why, note = _table_pair(a, b, texts, datasets)
            compared += status is not None or why == 'consistent'
            if why:
                skipped[why] = skipped.get(why, 0) + 1
            if status and (worst is None or status == 'confirmed' and worst[0] != 'confirmed'):
                worst = (status, a, b, note)
        if not compared:
            continue
        key = metric if role == 'metric_value' else COUNT_KEYS[role]
        ident = f'ledger.table_conflict.{key}.{split}.{_slug(subject)}'
        if worst:
            findings.append(_table_conflict_record(ident, worst[0], worst[1], worst[2], worst[3], texts))
        checks[ident] = worst[0] if worst else 'clear'
    return findings, checks


def _table_partition(cells, all_cells, texts):
    """Within one table, do the split counts add up to the total printed next to them?"""
    groups = {}
    for cell in cells:
        if cell['role'] != 'sample_count' or cell['table']['split_from'] not in ('header', 'row'):
            continue
        axis = cell['table']['row'] if cell['table']['split_from'] == 'header' else cell['table']['column']
        groups.setdefault((cell['paragraph_id'], cell['table']['split_from'], axis), []).append(cell)
    findings, checks = [], {}
    for (pid, split_from, axis), members in groups.items():
        by_split = {}
        for cell in members:
            by_split.setdefault(cell['split'], []).append(cell)
        if len(by_split.get('total', [])) != 1 or any(len(items) != 1 for items in by_split.values()):
            continue
        parts = [by_split[split][0] for split in ('train', 'validation', 'test') if split in by_split]
        if len(parts) < 2:
            continue
        total = by_split['total'][0]
        table = total['table']
        name = table['row_label'] if split_from == 'header' else table['header']
        ident = f"ledger.table_partition.t{_slug(table['number'])}.{_slug(name)}"
        if sum(_exact(m) for m in parts) == _exact(total):
            checks[ident] = 'clear'
            continue
        # Another count in the same row (an "unlabelled" column, say) may be a split the program cannot name.
        line = {m['id'] for m in members}
        stray = [m for m in all_cells if m['paragraph_id'] == pid and m['id'] not in line
                 and (m['role'] == 'sample_count' or m['role'] is None and m['reason'] == 'role_unreadable')
                 and (m['table']['row'] if split_from == 'header' else m['table']['column']) == axis]
        status = 'unverified' if stray else 'confirmed'
        label = '、'.join(f"{SPLIT_LABELS[m['split']]} {_shown(m)}" for m in parts)
        detail = (f"表 {table['number']}{('「' + name + '」') if name else ''}中{label}，合计 "
                  f"{sum(_exact(m) for m in parts)}；同表的合计写作 {_shown(total)}。"
                  + ('同一行（列）还有程序读不出划分名的计数，无法确认是否构成全部样本，需人工核对。' if stray
                     else '这些划分与合计印在同一行（列），按表格结构应构成全部样本。'))
        findings.append(_record(ident, status, 'high' if status == 'confirmed' else 'medium',
                                '表内各划分样本量之和与合计不一致', detail, [total] + parts,
                                _evidence('合计', total, texts) + [item for m in parts
                                                                  for item in _evidence(SPLIT_LABELS[m['split']], m, texts)],
                                '核对表中各划分与合计；若还有未列出的划分，请在表中补列或在表注说明。'))
        checks[ident] = status
    return findings, checks


def audit_ledger(document, *, legacy_split_binding=False):
    """Run every consistency rule; same result shape and status vocabulary as engine.audit_role.

    Each ticket id names the quantity it is about and doubles as its check key,
    so engine.rebuttal can close the ticket when a later review finds the same
    quantity consistent.
    """
    ledger = build_ledger(document, legacy_split_binding=legacy_split_binding)
    typed = [m for m in ledger['mentions'] if m['status'] == 'typed']
    # Prose rules see only prose and records, exactly as before tables were read.
    prose = [m for m in typed if m['source'] != 'table']
    cells = [m for m in typed if m['source'] == 'table']
    texts = {p['id']: p['text'] for p in document['manuscript'].get('paragraphs', [])}
    skipped, findings, checks = {}, [], {}
    for rule in (_conflicts, _ratio, _partition, _significance):
        found, states = rule(prose, texts, skipped, document.get('experiment'))
        findings.extend(found)
        checks.update(states)
    if cells:
        all_cells = [m for m in ledger['mentions'] if m['source'] == 'table']
        for found, states in (_table_conflicts(cells, [m for m in prose if m['source'] == 'prose'], texts, skipped),
                              _table_partition(cells, all_cells, texts)):
            findings.extend(found)
            checks.update(states)
    return transport_numbers({
        'id': ROLE, 'name': NAME, 'method': METHOD, 'findings': findings, 'checks': checks,
        'ledger_hash': ledger['ledger_hash'], 'ledger_stats': ledger['stats'], 'pairs_not_compared': skipped,
        'limitations': LIMITATIONS})


def verify_ledger_result(result, document):
    """Recompute and compare: the result must be reproducible and its span anchors verbatim."""
    try:
        fresh = audit_ledger(document)
        if fresh['ledger_hash'] != result['ledger_hash']:
            fresh = audit_ledger(document, legacy_split_binding=True)
        return (digest(fresh) == digest(result)
                and verify_span_anchors([a for f in result['findings'] for a in f['anchors']], document))
    except (KeyError, TypeError, ValueError):
        return False
