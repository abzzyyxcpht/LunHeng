"""Deterministic claim ledger: typed numeric mentions bound to verbatim spans.

The ledger reads the manuscript itself instead of author-typed fields. A
mention is a number, or one half of a "k of n" phrase, with a role, a metric
and a data split read from the wording around it. Every mention records the
exact character span it was read from, so a reader can check it without
trusting this module. Nothing here decides that a manuscript is wrong; that
is the job of ``ledger_rules``. No model, network, randomness or clock.

The limits are deliberate and are reported in the ledger:

- identifier digits, bracketed citations, figure and section numbers, years
  with date wording, confidence levels and numeric ranges are excluded and
  listed with a reason;
- a mention whose role, metric or split cannot be read stays ``unresolved``
  and is never compared with anything; one with a hedge ("about", "at
  least", "from X to Y") stays ``qualified`` and is never compared either;
- these are wording rules, not understanding: they miss numbers described
  indirectly and can attach a mention to a wrong nearby keyword.
"""
from __future__ import annotations

import re
from bisect import bisect_right
from decimal import Decimal
from fractions import Fraction

from .engine import digest
from .json_values import transport_numbers
from .tables import TABLE_KIND, numeric_cell, validate_table

SCHEMA_VERSION = 'lunheng.claim-ledger.v1'
MAX_MENTIONS = 5000
LEFT_WINDOW = 90
RIGHT_WINDOW = 30
CONTEXT_CHARS = 400
LIMITATIONS = [
    '主张账本只按固定词表读取数字周围的指标名、数据划分名和样本量名词；换一种说法就读不到，读不到的数字记为未解析，不参与任何比较。',
    '指标名、划分名与数字的对应来自就近原则，不是语义理解；相邻多个指标或多个划分时可能挂错，程序无法发现这类挂错。',
    '数据划分可以由所在段落或全文唯一划分推断得到；推断可能错，账本为每条记录保留推断来源，规则只在划分名紧邻数字时确认冲突。',
    'K/M/B 缩写按千、百万、十亿解读；英文数词只识别零到九十九；不识别其他语言的数词。',
    '实验记录（test_rows、train_ids）在结构合法时作为来源为 records 的主张写入账本，其数值由程序逐行重算。',
    '账本不判断稿件对错，不验证数据真实性，也不比较它不能确认指同一对象的数值。',
    '表格单元格的指标、数据划分与单位按其列头、所在行的行名和表题的固定词表读出，方法或数据集名取自首列；'
    '表头写法超出词表、或一列同时写了多个指标或划分时，该单元格记为未解析。章节标题和参考文献条目不读取数字。',
]
# Paragraph kinds the ledger does not read numbers from.
SKIPPED_KINDS = ('heading', 'reference', 'code')


def _ascii(pattern):
    """ASCII word guards, so a keyword also matches next to CJK characters."""
    return r'(?<![A-Za-z0-9_])(?:' + pattern + r')(?![A-Za-z0-9_])'


_SIMPLE_METRIC = r'accuracy|acc|precision|recall|f1|error|auc|bleu|loss|正确率|准确率|召回率|错误率'
_METRICS = [
    ('error_rate', r'error[\s-]?rates?|错误率'),
    ('precision', r'precision|查准率'),
    ('recall', r'recall|查全率|召回率'),
    ('f1', r'(?:macro|micro|weighted)?[\s-]?f1(?:[\s-]?score)?'),
    ('auc', r'auroc|(?:roc[\s-]?)?auc(?:[\s-]?roc)?'),
    ('bleu', r'bleu'),
    ('rouge', r'rouge'),
    ('perplexity', r'perplexity|困惑度'),
    ('miou', r'm(?:ean)?[\s-]?iou'),
    ('dice', r'dice'),
    ('map', r'm[\s-]?ap'),
    ('loss', r'loss|损失'),
    ('accuracy', r'accuracy|acc|正确率|准确率'),
]
_METRIC_RE = re.compile('|'.join(f'(?P<{name}>{_ascii(pattern)})' for name, pattern in _METRICS), re.I)
_SET_NOUN = r'(?:sets?|split|data|partition|portion|subset|samples?|examples?|records?|rows)'
_SPLITS = [
    ('validation', rf'(?:validation|development|dev|valid)\s+{_SET_NOUN}|验证集|开发集|校验集', r'valid|validation|dev|验证|开发'),
    ('train', rf'(?:training|train)\s+{_SET_NOUN}|训练集', r'train|training|训练'),
    ('test', rf'(?:testing|test|evaluation|eval|hold[\s-]?out|held[\s-]?out)\s+{_SET_NOUN}|测试集|评估集|最终评估'
               r'|final\s+evaluation(?![A-Za-z])|evaluation\s+(?:uses?|used|contains?|contained|includes?|included|has|had|comprises?|covers?|covered|involves)(?![A-Za-z])', r'test|testing|测试|评估'),
]
_SPLIT_RE = re.compile('|'.join(
    f'(?P<{name}>{_ascii(pattern)})|(?P<{name}_adj>{_ascii(adjective + rf"(?=(?:[\s-]+(?:set[\s-]+)?)?(?:{_SIMPLE_METRIC}))")})'
    for name, pattern, adjective in _SPLITS), re.I)
_KNOWN_SET_WORDS = {'test', 'testing', 'training', 'train', 'validation', 'development', 'dev', 'valid', 'evaluation',
                    'eval', 'holdout', 'held-out', 'data', 'same', 'whole', 'entire', 'full', 'complete', 'this', 'that',
                    'its', 'their', 'given', 'underlying', 'combined', 'overall', 'original', 'resulting', 'target',
                    'unlabeled', 'labelled', 'labeled', 'reference'}
_UNKNOWN_SET_RE = re.compile(_ascii(r'([A-Za-z][A-Za-z-]*)') + r'\s+(?:sub\s*)?sets?\b', re.I)
_TOTAL_CUE = re.compile(r'(?:共|合计|总共|总计|一共|altogether|in\s+total|total(?:ing|led)?|overall|taken\s+together)\s*(?:of|:|：)?\s*$', re.I)
# An explicit Chinese assignment, e.g. “8 条记录作为独立测试集”. Requiring the
# assignment to finish the clause excludes alternatives such as “训练集或测试集”.
_CN_ASSIGNMENT = re.compile(
    r'[ \t]*(?:条|个|例|篇|张|行|名|位|份)[ \t]*'
    r'(?:记录|样本|数据|病例|图片|图像|受试者|参与者|文献)?[ \t]*'
    r'(?:作为|用作|划入|分入|归入|纳入|组成|构成|作)[ \t]*(?:独立的?|单独的?)?[ \t]*'
    r'(?:(?P<train>训练集)|(?P<test>测试集|评估集)|(?P<validation>验证集|开发集|校验集))'
    r'[ \t]*(?=$|[，,；;。！？!?\n]|、[ \t]*\d)')
_CLAUSE_BREAK = re.compile(r'[，,、；;。！？!?\n]')
_CN_UNASSERTED = re.compile(r'没有|并未|并非|不曾|不会|不能|不应|不再|[不未](?:将|把|取|选)|如果|假如|假设|若|计划|拟将')

_COUNT_NOUNS = (r'rows?|examples?|samples?|records?|instances?|items?|cases?|subjects?|patients?|participants?|'
                r'documents?|images?|sentences?|queries?|entries|observations|data[\s-]?points?|articles?|pairs?|'
                r'annotations|units|dimensions|features|nodes|neurons|tokens|words')
_REPETITION_NOUNS = r'seeds?|runs?|epochs?|iterations?|trials?'
_COUNT_RIGHT = re.compile(rf'\s*[-\s]\s*(?P<noun>{_COUNT_NOUNS})(?![A-Za-z-])|^\s*(?P<cn>条|个|例|篇|张|行|名|位|份)', re.I)
_N_EQUALS = re.compile(r'(?<![A-Za-z])n\s*=\s*$', re.I)
_PARAMETER = re.compile(r'(?<![A-Za-z0-9_])([A-Za-z][A-Za-z0-9_]{0,3})\s*=\s*$', re.I)
_CORRECT = r'correct|correctly|matching|accurate|right'
_CORRECT_RIGHT = re.compile(rf'\s+(?:(?:are|were|is|was)\s+)?(?:{_CORRECT})(?![A-Za-z])', re.I)
_CORRECT_LEFT = re.compile(rf'(?:{_CORRECT})(?![A-Za-z])(?:\s+(?:predictions?|labels?|answers?|cases?|examples?|rows?|records?|instances?|items?|count|number))?\s*(?:[:=]|\bof|\bis|\bwas|\bare|\bwere)?\s*$', re.I)
_P_LEFT = re.compile(r'(?<![A-Za-z])p\s*-?\s*(?:value)?\s*(<=|>=|<|>|≤|≥|=)\s*$', re.I)
_P_VALUE_OF = re.compile(r'(?<![A-Za-z])p\s*-?\s*value\s*(?:of|was|is|:)\s*$', re.I)
_THRESHOLD_BEFORE = re.compile(r'(?:threshold|significance\s+level|alpha|α|criterion|阈值|显著(?:性)?水平)[^.;,，]{0,15}?\bp\s*-?\s*(?:value)?\s*(?:<=|>=|<|>|≤|≥|=)\s*$', re.I)
_THRESHOLD_AFTER = re.compile(r'\s*[^.;,，]{0,40}?(?:threshold|significance\s+level|alpha|criterion|阈值|显著(?:性)?水平)', re.I)
_NEAR = re.compile(r'^(?:\s*(?:of|is|was|are|were|the|a|an|at|to|about|only|=|:|为|达到|只有|约|-|–|—)\s*)*$')

_D = r'\d+(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+'
_W = (r'(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|'
      r'seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)'
      r'(?:-(?:one|two|three|four|five|six|seven|eight|nine))?')
_WORD_NUMBERS = dict(zip(
    'zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen '
    'eighteen nineteen twenty thirty forty fifty sixty seventy eighty ninety'.split(),
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 30, 40, 50, 60, 70, 80, 90]))
_NUM = rf'(?:{_D}|{_W})'
_TOKEN = re.compile(rf'''
    (?P<pm>(?P<pm_m>{_D})\s*(?P<pm_pct>[%％])?\s*(?:±|\+/-|\+/−)\s*(?P<pm_u>\d+(?:\.\d+)?)(?P<pm_pct2>[%％])?)
  | (?P<pct>(?P<pct_m>{_D})\s*[%％])
  | (?P<sc>(?P<sc_m>{_D})\s*(?P<sc_k>[KMB])(?![A-Za-z0-9]))
  | (?P<fr>(?P<fr_a>\d+)\s*/\s*(?P<fr_b>\d+))
  | (?P<num>{_D})
  | (?P<word>(?<![A-Za-z0-9_])(?:{_W})(?![A-Za-z0-9_]))
''', re.I | re.X)
_PHRASES = [
    re.compile(rf'(?P<k>{_NUM})\s+(?:of|out\s+of)\s+(?P<n>{_NUM})(?=\s+(?:{_CORRECT})(?![A-Za-z]))', re.I),
    re.compile(rf'(?P<k>{_NUM})\s+(?:{_CORRECT})(?![A-Za-z])[^,.;:;]{{0,40}}?\b(?:among|across|in|of|out\s+of|over)\s+(?P<n>{_NUM})', re.I),
    re.compile(rf'(?P<n>{_NUM})[\s-](?:rows?|examples?|samples?|records?|instances?|items?|cases?)(?![A-Za-z])[^.;]{{0,40}}?\b(?P<k>{_NUM})\s+(?:are|were|is|was)?\s*(?:{_CORRECT})(?![A-Za-z])', re.I),
    re.compile(r'(?P<k>\d+)\s*条[^，。；,;]{0,6}?(?:正确|匹配)'),
    re.compile(r'(?P<n>\d+)\s*行[^。；;]{0,14}?(?P<k>\d+)\s*行(?:正确|匹配)'),
    re.compile(rf'(?P<k>{_NUM})\s+of\s+(?:which|them|these|those)\s+(?:are|were|is|was)\s+(?:{_CORRECT})(?![A-Za-z])', re.I),
]
_RANGE = re.compile(rf'(?P<a>{_D})\s*(?:-|–|—|~|至|到)\s*(?P<b>{_D})')
_REF_LEFT = re.compile(r'(?<![A-Za-z0-9_])(?:fig(?:ure)?s?\.?|tables?|sections?|sec\.|eq(?:uation)?s?\.?|algorithms?|'
                       r'appendi(?:x|ces)|chapters?|layers?|heads?|pages?|pp\.|vol(?:ume)?s?\.?|issue|step|stage|phase|'
                       r'part|[#§]|第)\s*(?:\d+\s*(?:[.,]\s*)?)*$', re.I)
_MONTHS = (r'jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|'
           r'sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?')
_YEAR_LEFT = re.compile(rf'(?i)(?:(?:in|since|from|by|between|until|during|before|after|dated|copyright|©)\s*\(?\s*'
                        rf'(?:(?:{_MONTHS})\s*,?\s*)?$|(?:{_MONTHS})\s*,?\s*$|et\s+al\.,?\s*$|al\.\s*$|arXiv:\s*$)')
_YEAR_RIGHT = re.compile(rf'(?i)^\s*(?:(?:[–—-]|to|and)\s*\d{{4}}(?!\d)|(?:{_MONTHS})(?![A-Za-z]))')
_CI_RIGHT = re.compile(r'\s*(?:CI\b|C\.I\.|confidence\b|credible\b)', re.I)
_CI_LEFT = re.compile(r'(?:\bCI|\bconfidence\s+(?:level|interval)s?|credible\s+interval)\s*(?:of|is|was|=)?\s*$', re.I)
_ENTITY = re.compile(r'(?<![A-Za-z0-9_])[A-Za-z0-9]+(?:[-_.][A-Za-z0-9]+)*')
_NOT_NAMES = re.compile(_ascii(_SIMPLE_METRIC + r'|auroc|roc|miou|iou|bleu|rouge|dice|ci|sd|se|or|hr|rr|pdf|doi|url|api|'
                               r'gpu|cpu|usa|uk|covid|ii|iii|iv|a|b|c|d|e|x|y|t|z|p|r|n'), re.I)
_Q_BOUND = re.compile(r'(?:>|<|≤|≥|less\s+than|under|at\s+least|at\s+most|more\s+than|no\s+(?:more|fewer)\s+than|up\s+to|over|不到|至少|至多|超过|不足)\s*$', re.I)
_Q_APPROX = re.compile(r'(?:about|approximately|around|roughly|nearly|almost|~|≈|约|大约|接近)\s*$', re.I)
_Q_FROM = re.compile(r'(?:from|between)\s*$', re.I)
_Q_TO = re.compile(r'(?:to|up\s+to|down\s+to)\s*$', re.I)
_Q_DELTA = re.compile(r'(?:(?:improv|gain|increas|decreas|reduc|drop|ris|fell|fall|differ|delta|outperform|提高|提升|降低|下降|相差)'
                      r'(?![A-Za-z])[^.;]{0,30}?\b(?:by|over)\s*|by\s*|了\s*)$', re.I)
_Q_BEST = re.compile(r'(?:best|highest|lowest|maximum|minimum|peak|optimal|最高|最低|最大|最小)(?:\s+\w+){0,3}\s*(?:of|is|was|:)?\s*$', re.I)
_Q_BEST_RIGHT = re.compile(r'\s*(?:best|maximum|peak|best-performing)\b', re.I)
_Q_SUBSET = re.compile(r'(?:subset|sampled|sampl(?:e|ing)|randomly|fraction|of\s+these|of\s+them|portion|抽取|抽样|采样)(?![A-Za-z])[^.;]{0,30}$', re.I)
_Q_FROM_SET_RIGHT = re.compile(r'\s*(?:(?:drawn|taken|selected|sampled|chosen|kept|retained|used)\s+){0,2}(?:from|out\s+of)\s+the\s+(?:\w+[\s-]+){0,2}set', re.I)
_Q_UNCERTAINTY_ONLY = re.compile(r'[±]\s*$')


def _number(raw):
    """Return (exact value, printed form, printed decimals) for a numeric token."""
    text = raw.replace(',', '').strip()
    if re.fullmatch(r'[A-Za-z-]+', text):
        parts = text.lower().split('-')
        value = _WORD_NUMBERS[parts[0]] + (_WORD_NUMBERS[parts[1]] if len(parts) == 2 else 0)
        return Fraction(value), str(value), 0
    printed = format(Decimal(text), 'f')
    decimals = len(printed) - printed.index('.') - 1 if '.' in printed else 0
    return Fraction(printed), printed, decimals


def _quantity(raw, **extra):
    value, printed, decimals = _number(raw)
    return {'value': value, 'printed': printed, 'decimals': decimals, 'scale': 1, 'percent': False,
            'uncertainty': None, **extra}


def _export(value):
    return int(value) if value.denominator == 1 else float(value)


def _info(role, **fields):
    return {'role': role, 'metric': None, 'relation': None, 'exact': None, 'count_noun': None, **fields}


def _sentence_spans(text):
    """Sentence offsets in the original text; decimals and line breaks are not boundaries."""
    bounds = [0] + [m.end() for m in re.finditer(r'[.!?。！？;；](?=\s|$)', text)] + [len(text)]
    return [(a, b) for a, b in zip(bounds, bounds[1:]) if a < b]


def _paragraphs(document):
    manuscript = document.get('manuscript') if isinstance(document, dict) else None
    rows = manuscript.get('paragraphs', []) if isinstance(manuscript, dict) else None
    if not isinstance(rows, list) or len(rows) > 10000:
        raise ValueError('主张账本需要 manuscript.paragraphs 数组，且不能超过 10000 条')
    ids = []
    for row in rows:
        if (not isinstance(row, dict) or not isinstance(row.get('id'), str) or not row['id'].strip()
                or not isinstance(row.get('text'), str)):
            raise ValueError('每个段落必须有非空字符串 id 和 text 字符串')
        if row.get('kind') == TABLE_KIND:
            validate_table(row)
        ids.append(row['id'])
    if len(ids) != len(set(ids)):
        raise ValueError('paragraphs 有重复 id')
    return rows


def _exclusion(left, right, value, percent):
    """Name why a numeric token is not a reported quantity, or return None."""
    if re.search(r'\[[^\]]*$', left):
        return 'bracketed'
    if _REF_LEFT.search(left):
        return 'reference'
    if left and (re.match(r'[A-Za-z0-9_]', left[-1])
                 or (left[-1] in '-/:' and len(left) > 1 and re.match(r'[A-Za-z0-9]', left[-2]))
                 or re.match(r'[A-Za-z]', right[:1])):
        return 'embedded'
    if (not percent and value.denominator == 1 and 1000 <= value <= 2999 and not _COUNT_RIGHT.match(right)
            and not _N_EQUALS.search(left) and (_YEAR_LEFT.search(left) or _YEAR_RIGHT.match(right))):
        return 'year'
    if percent and (_CI_RIGHT.match(right) or _CI_LEFT.search(left)):
        return 'confidence_level'
    return None


def _near(between, strict):
    if re.search(r'\d', between):
        return False
    return not strict or len(between) <= 30 and bool(_NEAR.match(between))


def _nearest_metric(left, right, sentence, strict):
    """Metric named next to the number; a plain number needs it directly adjacent."""
    found = list(_METRIC_RE.finditer(left))
    if found and _near(left[found[-1].end():], strict):
        return found[-1].groupdict()
    for m in _METRIC_RE.finditer(right):
        if m.start() > (12 if strict else RIGHT_WINDOW):
            break
        if _near(right[:m.start()], strict):
            return m.groupdict()
    distinct = {name for m in _METRIC_RE.finditer(sentence) for name, hit in m.groupdict().items() if hit}
    return {name: name for name in distinct} if len(distinct) == 1 and not strict else None


def _metric_name(groups):
    return next((name for name, hit in groups.items() if hit), None) if groups else None


def _split_name(match):
    return next((name.removesuffix('_adj') for name, hit in match.groupdict().items() if hit), None)


def _split_for(text, start, end, sentence, sentence_offset):
    """Read the data split from nearby wording; record how direct the evidence is.

    ``adjacent`` means the split is named next to the number with no other
    number in between. Anything weaker (a keyword further away in a long
    sentence, the paragraph's or the document's only split) is kept, but the
    rules only confirm a conflict on direct evidence.
    """
    def direct(a, b):
        return not re.search(r'\d', text[a:b])

    if _TOTAL_CUE.search(text[max(sentence_offset, start - LEFT_WINDOW):start]):
        return 'total', 'adjacent'
    found = [(m.start() + sentence_offset, m.end() + sentence_offset, _split_name(m)) for m in _SPLIT_RE.finditer(sentence)]
    before = [item for item in found if item[1] <= start and start - item[1] <= LEFT_WINDOW]
    if before:
        return before[-1][2], 'adjacent' if direct(before[-1][1], start) else 'window'
    after = [item for item in found if item[0] >= end and item[0] - end <= RIGHT_WINDOW]
    if after:
        return after[0][2], 'adjacent' if direct(end, after[0][0]) else 'window'
    if any(word.lower() not in _KNOWN_SET_WORDS for word in _UNKNOWN_SET_RE.findall(sentence)):
        return None, 'named_other'
    distinct = sorted({item[2] for item in found})
    if len(distinct) == 1:
        return distinct[0], 'sentence'
    if distinct:
        return None, 'ambiguous'
    distinct = sorted({name for m in _SPLIT_RE.finditer(text) for name in [_split_name(m)] if name})
    return (distinct[0], 'paragraph') if len(distinct) == 1 else (None, 'unreadable')


def _name_like(token):
    """A dataset or model name: starts with a letter, yet is not a plain word or a known abbreviation."""
    return bool(re.match(r'[A-Za-z]', token) and not _NOT_NAMES.fullmatch(token)
                and (re.search(r'\d', token) or re.search(r'[A-Z]', token[1:])
                     or (len(token) > 1 and token.isupper() and not re.fullmatch(_MONTHS, token, re.I))))


def _entity(sentence, start, end):
    """Nearest name-like token (dataset, model), or None when none is nearby."""
    left = [(m.group(), m.end()) for m in _ENTITY.finditer(sentence[:start])]
    left = [item for item in left if start - item[1] <= LEFT_WINDOW and _name_like(item[0])]
    if left:
        return left[-1][0]
    for m in _ENTITY.finditer(sentence[end:]):
        if m.start() > RIGHT_WINDOW:
            break
        if _name_like(m.group()):
            return m.group()
    return None


def _qualifiers(left, right, after):
    found = []
    if _Q_BOUND.search(left[-25:]):
        found.append('bound')
    if _Q_APPROX.search(left[-25:]):
        found.append('approx')
    if _Q_FROM.search(left[-25:]) or (_Q_TO.search(left[-25:]) and re.search(r'\d', left[-40:])):
        found.append('transition')
    if _Q_DELTA.search(left[-LEFT_WINDOW:]):
        found.append('delta')
    if _Q_BEST.search(left[-40:]) or _Q_BEST_RIGHT.match(right):
        found.append('best')
    if _Q_SUBSET.search(left[-40:]) or _Q_FROM_SET_RIGHT.match(after):
        found.append('subset')
    if _Q_UNCERTAINTY_ONLY.search(left):
        found.append('uncertainty_only')
    return found


def _classify(left, right, after, sentence, number):
    """Read the role of one number from its wording; role None means not understood."""
    p = _P_LEFT.search(left)
    if p:
        threshold = _THRESHOLD_BEFORE.search(left) or _THRESHOLD_AFTER.match(after)
        return _info('threshold' if threshold else 'p_value',
                     relation=p.group(1), exact=p.group(1) == '=' or bool(_P_VALUE_OF.search(left)))
    if _N_EQUALS.search(left):
        return _info('sample_count', count_noun='n=')
    parameter = _PARAMETER.search(left)
    if parameter and not _METRIC_RE.fullmatch(parameter.group(1)):
        return _info(None, reason='parameter')
    noun = _COUNT_RIGHT.match(right)
    if noun:
        name = (noun.group('noun') or noun.group('cn') or '').lower()
        return _info('repetition' if re.fullmatch(_REPETITION_NOUNS, name) else 'sample_count', count_noun=name)
    if _CORRECT_RIGHT.match(right) or _CORRECT_LEFT.search(left):
        return _info('correct_count')
    strict = not number['percent'] and number['uncertainty'] is None
    if strict and number['value'] > 1000:
        return _info(None, reason='role_unreadable')
    groups = _nearest_metric(left, right, sentence, strict)
    if groups is not None:
        return _info('metric_value', metric=_metric_name(groups))
    return _info('metric_value') if not strict else _info(None, reason='role_unreadable')


def _unit(number, role):
    if number['percent']:
        return 'percent'
    if role in ('p_value', 'threshold'):
        return 'ratio'
    if role != 'metric_value':
        return 'count'
    return 'ratio' if number['value'] <= 1 else 'bare'


def _source_field(location):
    """只有真实工程来源存在时才扩展旧账本字段。"""
    return {'source_location': location} if isinstance(location, dict) and location.get('source_path') else {}


def _paragraph_source(paragraph, quote):
    """数值在来源片段中唯一出现时，把块级行范围细化到该数值所在行。"""
    locator = paragraph.get('locator') or {}
    excerpt = locator.get('source_excerpt')
    if not excerpt or not quote or excerpt.count(quote) != 1:
        return locator
    start = excerpt.index(quote)
    line = locator.get('line_start')
    if type(line) is not int:
        return locator
    refined = dict(locator)
    refined['line_start'] = line + excerpt[:start].count('\n')
    refined['line_end'] = refined['line_start'] + quote.count('\n')
    return refined


def _read_paragraph(paragraph, mentions, excluded, counter, legacy_split_binding):
    text, pid = paragraph['text'], paragraph['id']
    spans = _sentence_spans(text)
    starts = [a for a, _ in spans]
    claimed = set()

    def add(start, end, number, preset=None):
        counter[0] += 1
        s0, s1 = spans[bisect_right(starts, start) - 1]
        sentence = text[s0:s1]
        left, right = text[max(s0, start - LEFT_WINDOW):start], text[end:min(s1, end + RIGHT_WINDOW)]
        after = text[end:min(s1, end + 50)]
        info = preset or _classify(left, right, after, sentence, number)
        qualifiers = _qualifiers(left, right, after)
        if info['role'] in ('p_value', 'threshold'):
            qualifiers = [q for q in qualifiers if q != 'bound']
        needs_split = info['role'] in ('sample_count', 'correct_count', 'metric_value')
        split, source = _split_for(text, start, end, sentence, s0) if needs_split else (None, None)
        if not legacy_split_binding and info['role'] == 'sample_count':
            assigned = _CN_ASSIGNMENT.match(text, end, s1)
            if assigned:
                clause_left = _CLAUSE_BREAK.split(left)[-1]
                if not _SPLIT_RE.search(clause_left) and not _CN_UNASSERTED.search(clause_left):
                    split, source = assigned.lastgroup, 'adjacent'
        status, reason = 'typed', info.get('reason')
        if info['role'] is None:
            status, reason = 'unresolved', reason or 'role_unreadable'
        elif info['role'] == 'repetition':
            status, reason = 'modifier', None
        elif qualifiers:
            status, reason = 'qualified', 'qualified'
        elif info['role'] == 'metric_value' and info['metric'] is None:
            status, reason = 'unresolved', 'metric_unreadable'
        elif needs_split and split is None:
            status, reason = 'unresolved', 'split_' + (source or 'unreadable')
        relative = start - s0
        offset = max(0, min(relative - CONTEXT_CHARS // 2, len(sentence) - CONTEXT_CHARS))
        mentions.append({
            'id': f'M{counter[0]}', 'status': status, 'reason': reason, 'role': info['role'],
            'metric': info['metric'], 'split': split, 'split_source': source,
            'value': _export(number['value'] * number['scale']), 'printed': number['printed'],
            'decimals': number['decimals'], 'scale': number['scale'], 'unit': _unit(number, info['role']),
            'uncertainty': number['uncertainty'], 'relation': info['relation'], 'exact': info['exact'],
            'count_noun': info['count_noun'],
            'entity': _entity(sentence, start - s0, end - s0) if info['role'] == 'metric_value' else None,
            'qualifiers': qualifiers, 'source': 'prose', 'paragraph_id': pid,
            **_source_field(_paragraph_source(paragraph, text[start:end])),
            'span': {'start': start, 'end': end, 'quote': text[start:end]},
            'context': {'start': s0 + offset, 'end': s0 + offset + min(len(sentence), CONTEXT_CHARS),
                        'sentence_start': s0, 'sentence_end': s1, 'index': bisect_right(starts, start),
                        'quote': sentence[offset:offset + CONTEXT_CHARS]},
        })

    for pattern in _PHRASES:
        for m in pattern.finditer(text):
            k = m.span('k')
            if k[0] in claimed:
                continue
            claimed.add(k[0])
            add(*k, _quantity(m.group('k')), _info('correct_count', count_noun='phrase'))
            if 'n' in pattern.groupindex and m.span('n')[0] not in claimed:
                claimed.add(m.span('n')[0])
                add(*m.span('n'), _quantity(m.group('n')), _info('sample_count', count_noun='phrase'))
    for m in _RANGE.finditer(text):
        pair = [m.span('a'), m.span('b')]
        if any(a in claimed for a, _ in pair):
            continue
        for a, b in pair:
            claimed.add(a)
            excluded.append({'paragraph_id': pid, 'start': a, 'end': b, 'text': text[a:b], 'reason': 'range'})
    for m in _TOKEN.finditer(text):
        groups = m.groupdict()
        if groups['fr'] is not None:
            start, end = m.span('fr')
            b = int(m.group('fr_b'))
            add(start, end, {'value': Fraction(int(m.group('fr_a')), b) if b else Fraction(0), 'printed': m.group('fr'),
                             'decimals': 0, 'scale': 1, 'percent': False, 'uncertainty': None},
                _info(None, reason='fraction'))
            continue
        if groups['pm'] is not None:
            start, end = m.span('pm_m')
            uncertainty = _number(m.group('pm_u'))
            number = _quantity(m.group('pm_m'), percent=groups['pm_pct'] is not None,
                               uncertainty={'value': _export(uncertainty[0]), 'printed': uncertainty[1], 'decimals': uncertainty[2]})
        elif groups['pct'] is not None:
            start, end = m.span('pct_m')
            number = _quantity(m.group('pct_m'), percent=True)
        elif groups['sc'] is not None:
            start, end = m.span('sc_m')
            number = _quantity(m.group('sc_m'), scale={'k': 10 ** 3, 'm': 10 ** 6, 'b': 10 ** 9}[groups['sc_k'].lower()])
        else:
            group = 'num' if groups['num'] is not None else 'word'
            start, end = m.span(group)
            number = _quantity(m.group(group))
        if start in claimed:
            continue
        reason = 'not_a_quantity' if number['scale'] == 1 and not number['percent'] and number['value'] >= 10 ** 10 else None
        reason = reason or _exclusion(text[max(0, start - 60):start], text[m.end():m.end() + 30], number['value'], number['percent'])
        if reason:
            claimed.add(start)
            excluded.append({'paragraph_id': pid, 'start': start, 'end': end, 'text': text[start:end], 'reason': reason})
        else:
            claimed.add(start)
            add(start, end, number)


_HEADER_SPLITS = [
    ('validation', r'val|valid|validation|dev|development|验证(?:集)?|开发(?:集)?'),
    ('train', r'train|training|trn|训练(?:集)?'),
    ('test', r'test|testing|tst|held[\s-]?out|hold[\s-]?out|测试(?:集)?'),
    ('total', r'total|all|overall|sum|合计|总计|总数|全部'),
]
_HEADER_SPLIT_RE = re.compile('|'.join(f'(?P<{name}>{_ascii(pattern)})' for name, pattern in _HEADER_SPLITS), re.I)
_COUNT_CUE = re.compile(_ascii(r'#|no\.|num\.?|number(?:\s+of)?|count|counts|size|sizes|samples?|examples?|instances?|'
                               r'images?|sentences?|documents?|records?|pairs?|queries|questions|subjects|patients|'
                               r'participants|statistics|stats|split|splits') + r'|#|样本|数量|条数|例数|规模|统计|划分', re.I)
_NOT_COUNT = re.compile(_ascii(r'params?|parameters|flops|macs|gflops|latency|time|speed|fps|throughput|memory|mem|'
                               r'gpu|hours?|epochs?|layers?|dim|dims|hidden|heads?|batch|lr|seed|seeds|runs?|year|'
                               r'k|rank|top[\s-]?\d+|参数量?|时间|速度|显存|轮次'), re.I)
_AGGREGATE = re.compile(_ascii(r'avg\.?|average|mean|overall|total|all|sum|平均|总体|合计'), re.I)
_SPREAD = re.compile(_ascii(r'std|s\.d\.|sd|stdev|std\.?\s*dev\.?|variance|var|ci|sem|标准差|方差') + r'|±', re.I)
_VARIANT = re.compile(_ascii(r'top[\s-]?\d+|@\d+|k\s*=\s*\d+'), re.I)
_TABLE_BEST = re.compile(_ascii(r'best|max|maximum|peak|最佳|最高|最好'), re.I)
_TABLE_DELTA = re.compile(_ascii(r'gain|improvement|delta|diff|difference|change|提升|增益|差值') + r'|Δ|∆', re.I)
_OURS_LABEL = re.compile(r'\(\s*ours\s*\)|（\s*ours\s*）|^\s*ours?\s*$|^\s*(?:our|the\s+proposed|proposed)\b|本文|我们的?', re.I)
_GENERIC_LABELS = re.compile(r'^(?:method|methods|model|models|approach|baseline|baselines|dataset|datasets|setting|'
                             r'split|metric|name|system|方法|模型|数据集|划分|指标)$', re.I)


def _distinct(pattern, text, group_name=None):
    found = set()
    for match in pattern.finditer(text or ''):
        found.update(name for name, hit in match.groupdict().items() if hit)
    return found


def _canonical(label):
    """Lower-case name with footnote marks and an "(ours)" tag removed; '' when nothing is left."""
    text = re.sub(r'\(\s*ours\s*\)|（\s*ours\s*）|[*†‡§¶✓]+', ' ', label or '', flags=re.I)
    return re.sub(r'\s+', ' ', text).strip().lower()


def _subject(label):
    """(subject, aliases) for a row label: what a sentence must name to refer to this row."""
    name = _canonical(label)
    if not name or _GENERIC_LABELS.match(name) or _distinct(_HEADER_SPLIT_RE, name) or _distinct(_METRIC_RE, name):
        return None, []
    aliases = [name]
    if _OURS_LABEL.search(label):
        aliases.append('ours')
        if re.fullmatch(r'(?:ours?|our\s+(?:method|model|approach)|(?:the\s+)?proposed(?:\s+\w+)?)', name):
            name, aliases = 'ours', ['ours']
    return name, list(dict.fromkeys(aliases))


def name_tokens(text):
    """Name-like tokens (datasets, models) in a header or caption, lower-cased."""
    return sorted({m.group().lower() for m in _ENTITY.finditer(text or '') if _name_like(m.group())})


def _header(table, text, column):
    """Column header: the distinct header cells stacked above a column, top to bottom."""
    parts, seen = [], set()
    for row in table['cells'][:table['header_rows']]:
        start, end = row[column]
        if start == end or (start, end) in seen:
            continue
        seen.add((start, end))
        parts.append(text[start:end])
    return ' '.join(parts)


def _line_bounds(text, offset):
    start = text.rfind('\n', 0, offset) + 1
    end = text.find('\n', offset)
    return start, len(text) if end == -1 else end


BOUNDED_METRICS = ('accuracy', 'error_rate', 'precision', 'recall', 'f1', 'auc', 'miou', 'dice', 'map')


def _cell_reading(header, label, caption, number):
    """Role, metric and split of a table cell from its column header, row label and caption.

    The header is read first, then the row label (a table whose rows are
    metrics or splits), and the caption last. Returns a dict with ``role``
    (None when the cell cannot be typed) and ``reason`` for anything left open.
    """
    integer = number['decimals'] == 0 and not number['percent'] and number['uncertainty'] is None
    where = f'{header} {label}'
    if _SPREAD.search(header) and not number['uncertainty']:
        return {'role': None, 'reason': 'spread_column'}
    metrics, metric_text = _distinct(_METRIC_RE, header), header
    if not metrics:
        metrics, metric_text = _distinct(_METRIC_RE, label), label
    if not metrics and _NOT_COUNT.search(where):
        return {'role': None, 'reason': 'not_a_quantity'}
    # The cell's own header or row outranks the caption: a count noun there makes a count,
    # otherwise a metric named in the caption wins over a count noun in the caption.
    count_cue = integer and bool(_COUNT_CUE.search(where))
    if not metrics and not count_cue:
        metrics, metric_text = _distinct(_METRIC_RE, caption), caption
        count_cue = integer and not metrics and bool(_COUNT_CUE.search(caption))
    splits, split_source, split_from = _distinct(_HEADER_SPLIT_RE, header), 'table_header', 'header'
    if not splits:
        splits, split_from = _distinct(_HEADER_SPLIT_RE, label), 'row'
    if not splits:
        splits, split_source, split_from = _distinct(_HEADER_SPLIT_RE, caption) - {'total'}, 'caption', 'caption'
    if len(metrics) > 1:
        return {'role': None, 'reason': 'metric_ambiguous'}
    if metrics:
        if _VARIANT.search(metric_text):
            return {'role': None, 'reason': 'metric_variant'}
        if _AGGREGATE.search(header) or 'total' in splits:
            return {'role': None, 'reason': 'aggregate_column'}
        info = {'role': 'metric_value', 'metric': next(iter(metrics))}
    elif count_cue:
        info = {'role': 'sample_count', 'metric': None}
    else:
        return {'role': None, 'reason': 'role_unreadable'}
    if len(splits) > 1:
        return {**info, 'reason': 'split_ambiguous', 'split': None, 'split_source': None, 'split_from': None}
    return {**info, 'reason': None, 'split': next(iter(splits), None), 'split_source': split_source if splits else None,
            'split_from': split_from if splits else None}


def _read_table(paragraph, mentions, excluded, counter):
    """Read every numeric body cell of a table paragraph into a mention.

    A cell's quantity is read from its column header, its row label and the
    caption, never from neighbouring cells. Cells continued from a merged cell
    are read once, at the cell they continue.
    """
    validate_table(paragraph)
    text, table, pid = paragraph['text'], paragraph['table'], paragraph['id']
    cells, labels = table['cells'], table['label_columns']
    caption = table.get('caption') or ''
    caption_percent = bool(re.search(r'[%％]', caption))
    headers = [_header(table, text, column) for column in range(len(cells[0]))]
    seen = set()
    for r in range(table['header_rows'], len(cells)):
        label_cells = [text[a:b].strip() for a, b in cells[r][:labels]]
        label = next((item for item in reversed(label_cells) if item), '')
        others = [item for item in label_cells if item and item != label]
        subject, aliases = _subject(label)
        for c in range(labels, len(cells[r])):
            start, end = cells[r][c]
            if (start, end) in seen or start == end:
                continue
            seen.add((start, end))
            match = numeric_cell(text[start:end])
            if not match:
                continue
            header = headers[c]
            names = [name for name in name_tokens(' '.join([caption, header, *others])) if name not in aliases]
            explicit = bool(match.group('pct')) or bool(re.search(r'[%％]', header))
            uncertainty = None
            if match.group('u'):
                u = _number(match.group('u'))
                uncertainty = {'value': _export(u[0]), 'printed': u[1], 'decimals': u[2]}
            scale = {'k': 10 ** 3, 'm': 10 ** 6, 'b': 10 ** 9}.get((match.group('k') or '').lower(), 1)
            number = _quantity(match.group('m'), percent=explicit, uncertainty=uncertainty, scale=scale)
            reading = _cell_reading(header, label, caption, number)
            unit_from = 'cell' if match.group('pct') else 'header' if explicit else None
            if reading['role'] == 'metric_value' and not explicit:
                if caption_percent:
                    number['percent'], unit_from = True, 'caption'
                elif reading['metric'] in BOUNDED_METRICS and 1 < number['value'] <= 100:
                    # A bounded ratio printed above 1 can only be on the percent scale.
                    number['percent'], unit_from = True, 'bounded_metric'
            role = reading.get('role')
            qualifiers = []
            if _TABLE_BEST.search(header):
                qualifiers.append('best')
            if _TABLE_DELTA.search(header) or _TABLE_DELTA.search(label):
                qualifiers.append('delta')
            status, reason = 'typed', reading.get('reason')
            if role is None:
                status, reason = 'unresolved', reason or 'role_unreadable'
            elif qualifiers:
                status, reason = 'qualified', 'qualified'
            elif reading.get('split') is None:
                status, reason = 'unresolved', reason or 'split_unreadable'
            counter[0] += 1
            a, b = start + match.start('m'), start + match.end('m')
            source_cells = table.get('source_cells')
            source_location = source_cells[r][c] if source_cells else paragraph.get('locator')
            line_start, line_end = _line_bounds(text, start)
            mentions.append({
                'id': f'M{counter[0]}', 'status': status, 'reason': reason if status != 'typed' else None,
                'role': role, 'metric': reading.get('metric'), 'split': reading.get('split'),
                'split_source': reading.get('split_source'),
                'value': _export(number['value'] * number['scale']), 'printed': number['printed'],
                'decimals': number['decimals'], 'scale': number['scale'],
                'unit': _unit(number, role) if role else ('percent' if number['percent'] else 'bare'),
                'uncertainty': number['uncertainty'], 'relation': None, 'exact': None,
                'count_noun': 'table' if role == 'sample_count' else None,
                'entity': subject if role == 'metric_value' else None,
                'qualifiers': qualifiers, 'source': 'table', 'paragraph_id': pid,
                **_source_field(source_location),
                'span': {'start': a, 'end': b, 'quote': text[a:b]},
                'context': {'start': line_start, 'end': min(line_end, line_start + CONTEXT_CHARS),
                            'sentence_start': line_start, 'sentence_end': line_end, 'index': r + 1,
                            'quote': text[line_start:min(line_end, line_start + CONTEXT_CHARS)]},
                'table': {'number': table.get('number', ''), 'row': r + 1, 'column': c + 1, 'row_label': label,
                          'header': header, 'subject': subject, 'aliases': aliases, 'names': names,
                          'caption': caption[:200], 'unit_from': unit_from, 'split_from': reading.get('split_from'),
                          'body_rows': len(cells) - table['header_rows']},
            })


def _read_records(document, mentions, counter):
    """Recomputed row counts enter the ledger as mentions with a records source."""
    experiment = document.get('experiment') if isinstance(document, dict) else None
    if not isinstance(experiment, dict):
        return
    rows, train = experiment.get('test_rows', []), experiment.get('train_ids', [])
    entries = []
    if isinstance(rows, list) and rows and all(isinstance(r, dict) for r in rows):
        entries.append(('test', 'rows', len(rows), 'experiment.test_rows'))
        if all(all(type(r.get(k)) is int and r[k] in (0, 1) for k in ('y_true', 'y_pred')) for r in rows):
            entries.append(('test', 'matching rows', sum(r['y_true'] == r['y_pred'] for r in rows), 'experiment.test_rows'))
    if isinstance(train, list) and train and all(isinstance(x, str) and x.strip() for x in train):
        entries.append(('train', 'ids', len(train), 'experiment.train_ids'))
    for split, noun, value, ref in entries:
        counter[0] += 1
        role = 'correct_count' if noun == 'matching rows' else 'sample_count'
        mentions.append({
            'id': f'M{counter[0]}', 'status': 'typed', 'reason': None, 'role': role, 'metric': None,
            'split': split, 'split_source': 'records', 'value': value, 'printed': str(value), 'decimals': 0,
            'scale': 1, 'unit': 'count', 'uncertainty': None, 'relation': None, 'exact': None, 'count_noun': noun,
            'entity': None, 'qualifiers': [], 'source': 'records', 'paragraph_id': None,
            'ref': ref, 'span': None, 'context': None})


def _assign_default_split(mentions):
    """A metric without a readable split takes the document's only directly named split."""
    named = {m['split'] for m in mentions
             if m['role'] == 'metric_value' and m['status'] == 'typed' and m['split_source'] == 'adjacent'}
    if len(named) != 1:
        return
    for m in mentions:
        if (m['role'] == 'metric_value' and m['status'] == 'unresolved' and m['reason'] == 'split_unreadable'
                and m['metric']):
            m.update(split=next(iter(named)), split_source='document_default', status='typed', reason=None)


def build_ledger(document, *, legacy_split_binding=False):
    """Read every paragraph into mentions; recompute to validate a transported ledger."""
    paragraphs = _paragraphs(document)
    mentions, excluded, counter = [], [], [0]
    for paragraph in paragraphs:
        kind = paragraph.get('kind')
        if kind == TABLE_KIND:
            _read_table(paragraph, mentions, excluded, counter)
        elif kind not in SKIPPED_KINDS:
            _read_paragraph(paragraph, mentions, excluded, counter, legacy_split_binding)
    _read_records(document, mentions, counter)
    _assign_default_split(mentions)
    if len(mentions) > MAX_MENTIONS:
        raise ValueError(f'主张数量超过 {MAX_MENTIONS} 条上限')
    reasons = {}
    for item in excluded:
        reasons[item['reason']] = reasons.get(item['reason'], 0) + 1
    payload = transport_numbers({
        'schema_version': SCHEMA_VERSION, 'input_hash': digest(document),
        'mentions': mentions, 'excluded': excluded,
        'stats': {'typed': sum(m['status'] == 'typed' for m in mentions),
                  'qualified': sum(m['status'] == 'qualified' for m in mentions),
                  'unresolved': sum(m['status'] == 'unresolved' for m in mentions),
                  'modifier': sum(m['status'] == 'modifier' for m in mentions),
                  'excluded': len(excluded), 'excluded_by_reason': reasons},
        'limitations': LIMITATIONS})
    return {**payload, 'ledger_hash': digest(payload)}


def span_anchor(mention):
    """A locator a reader can check: the quoted number at its exact offsets."""
    table = mention.get('table')
    if table:
        row = table['row_label'] or f"第 {table['row']} 行"
        column = table['header'] or f"第 {table['column']} 列"
        label = f"表 {table['number']} · {row} · {column} · “{mention['span']['quote']}”"
    else:
        label = f"稿件 §{mention['paragraph_id']} 第 {mention['context']['index']} 句 · “{mention['span']['quote']}”"
    anchor = {'kind': 'span', 'ref': mention['paragraph_id'], 'paragraph_id': mention['paragraph_id'],
              'label': label,
              'start': mention['span']['start'], 'end': mention['span']['end'], 'quote': mention['span']['quote'],
              'context_start': mention['context']['start'], 'context_end': mention['context']['end'],
              'context_quote': mention['context']['quote']}
    source = mention.get('source_location') or {}
    if source.get('source_path'):
        anchor.update(source_path=source['source_path'], source_sha256=source.get('source_sha256'),
                      source_line_start=source.get('line_start'), source_line_end=source.get('line_end'))
    return anchor


def verify_span_anchors(anchors, document):
    """True iff every span anchor still quotes its paragraph at the recorded offsets."""
    texts = {p['id']: p['text'] for p in _paragraphs(document)}
    try:
        return all(texts[a['paragraph_id']][a['start']:a['end']] == a['quote']
                   and texts[a['paragraph_id']][a['context_start']:a['context_end']] == a['context_quote']
                   for a in anchors if a['kind'] == 'span')
    except (KeyError, TypeError):
        return False
