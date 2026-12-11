"""Conservative normalization of extracted PDF text, never model quotations.

Offsets are Python Unicode character offsets into the original extracted
paragraph. Edits are sorted, non-overlapping, and reversible. Only seven Latin
presentation ligatures are expanded; no NFKC or mathematical reflow is used.

ASCII wrap hyphens are removed only when the joined word already occurs intact
in this paragraph, the hyphenated form does not, and the left fragment is not an
ambiguous prefix. This is a disclosed extraction heuristic, not semantic proof.
Unknown compounds retain their hyphen. Visible tables, column gaps, headings,
and numerical lines retain line boundaries; PDF reading order is not repaired.
"""
from __future__ import annotations

import bisect
import re

NORMALIZATION_METHOD = 'pdf-text-canonical-v1'
MAX_RAW_CHARS = 100_000
MAX_NORMALIZED_CHARS = 300_000
LIGATURES = {'ﬀ': 'ff', 'ﬁ': 'fi', 'ﬂ': 'fl', 'ﬃ': 'ffi', 'ﬄ': 'ffl', 'ﬅ': 'st', 'ﬆ': 'st'}
_TRANSLATE = str.maketrans(LIGATURES)
_AMBIGUOUS_PREFIXES = {'re', 'co', 'non', 'anti', 'pro', 'ex', 'self', 'cross', 'well', 'ill',
                       'high', 'low', 'long', 'short', 'half', 'quasi'}
_KINDS = {'latin-ligature', 'whitespace', 'witnessed-dehyphenation', 'preserved-wrap-hyphen'}
_EDIT_FIELDS = {'start', 'end', 'before', 'after', 'kind'}
_WRAP = re.compile(r'([A-Za-z\uFB00-\uFB06][A-Za-z\uFB00-\uFB06-]*)'
                   r'(-[ \t]*(?:\r\n|\r|\n)[ \t]*)([a-z\uFB00-\uFB06]+)')


def _check_text(text, limit):
    if not isinstance(text, str) or len(text) > limit:
        raise ValueError('PDF 文本不是字符串或超过规范化长度上限')


def _check_edits(edits):
    if not isinstance(edits, list) or len(edits) > MAX_RAW_CHARS:
        raise ValueError('PDF 规范化编辑记录结构或数量无效')
    previous_end = 0
    for item in edits:
        if (not isinstance(item, dict) or set(item) != _EDIT_FIELDS
                or type(item['start']) is not int or type(item['end']) is not int
                or not previous_end <= item['start'] < item['end'] <= MAX_RAW_CHARS
                or not isinstance(item['before'], str) or not isinstance(item['after'], str)
                or item['end'] - item['start'] != len(item['before'])
                or len(item['after']) > MAX_NORMALIZED_CHARS
                or not isinstance(item['kind'], str) or item['kind'] not in _KINDS):
            raise ValueError('PDF 规范化编辑记录无效、重叠或越界')
        previous_end = item['end']


def apply_normalization_edits(raw, edits):
    """Validate exact source spans and apply edits without fuzzy matching."""
    _check_text(raw, MAX_RAW_CHARS)
    _check_edits(edits)
    parts, previous_end, size = [], 0, len(raw)
    for item in edits:
        if item['end'] > len(raw) or raw[item['start']:item['end']] != item['before']:
            raise ValueError('PDF 规范化编辑与原始提取文本不一致')
        size += len(item['after']) - len(item['before'])
        if size > MAX_NORMALIZED_CHARS:
            raise ValueError('PDF 规范化文本超过长度上限')
        parts.extend((raw[previous_end:item['start']], item['after']))
        previous_end = item['end']
    parts.append(raw[previous_end:])
    return ''.join(parts)


def restore_pdf_text(normalized, edits):
    """Reverse an edit record; recreates extraction text, not PDF page layout."""
    _check_text(normalized, MAX_NORMALIZED_CHARS)
    _check_edits(edits)
    parts, previous_end, delta = [], 0, 0
    for item in edits:
        start = item['start'] + delta
        end = start + len(item['after'])
        if not previous_end <= start <= end <= len(normalized) or normalized[start:end] != item['after']:
            raise ValueError('规范化文本与编辑记录不一致，无法恢复提取文本')
        parts.extend((normalized[previous_end:start], item['before']))
        previous_end = end
        delta += len(item['after']) - len(item['before'])
    parts.append(normalized[previous_end:])
    raw = ''.join(parts)
    _check_text(raw, MAX_RAW_CHARS)
    return raw


def _layout_sensitive(line):
    if '\t' in line or re.search(r' {3,}', line):
        return True
    words = re.findall(r'[A-Za-z\uFB00-\uFB06]+', line)
    numbers = re.findall(r'\d+(?:[.,]\d+)*', line)
    return (len(words) < 3 or (len(numbers) >= 2 and len(words) <= len(numbers) + 1)
            or bool(re.match(r'\s*\d+(?:\.\d+)*\s+[A-Z]', line)))


def normalize_pdf_text(raw):
    """Return (normalized, edits), with all source material kept outside prompts."""
    _check_text(raw, MAX_RAW_CHARS)
    edits = []
    lines = raw.splitlines(keepends=True) or ['']
    starts, position = [], 0
    for line in lines:
        starts.append(position)
        position += len(line)
    sensitive = [_layout_sensitive(line.rstrip('\r\n')) for line in lines]

    def sensitive_at(offset):
        index = max(0, min(len(lines) - 1, bisect.bisect_right(starts, offset) - 1))
        return sensitive[index]

    def add(start, end, after, kind):
        if raw[start:end] != after:
            edits.append({'start': start, 'end': end, 'before': raw[start:end], 'after': after, 'kind': kind})

    for position, char in enumerate(raw):
        if char in LIGATURES:
            add(position, position + 1, LIGATURES[char], 'latin-ligature')

    translated = raw.translate(_TRANSLATE)
    words = set(re.findall(r'(?<![\w-])[A-Za-z]+(?![\w-])', translated))
    compounds = set(re.findall(r'(?<![\w-])[A-Za-z]+(?:-[A-Za-z]+)+(?![\w-])', translated))
    wraps = []
    for match in _WRAP.finditer(raw):
        start, end = match.span(2)
        if sensitive_at(start) or sensitive_at(end):
            continue
        left, right = match.group(1).translate(_TRANSLATE), match.group(3).translate(_TRANSLATE)
        join = (left + right in words and left + '-' + right not in compounds
                and left.lower() not in _AMBIGUOUS_PREFIXES and '-' not in left)
        add(start, end, '' if join else '-', 'witnessed-dehyphenation' if join else 'preserved-wrap-hyphen')
        wraps.append((start, end))

    wrap_index = 0
    for match in re.finditer(r'\s+', raw):
        start, end = match.span()
        while wrap_index < len(wraps) and wraps[wrap_index][1] <= start:
            wrap_index += 1
        if wrap_index < len(wraps) and start < wraps[wrap_index][1] and end > wraps[wrap_index][0]:
            continue
        space = match.group()
        if start == 0 or end == len(raw):
            replacement = ''
        elif '\n' in space or '\r' in space:
            breaks = len(re.findall(r'\r\n|\r|\n', space))
            replacement = ('\n\n' if breaks > 1 else '\n') if (breaks > 1 or sensitive_at(start - 1) or sensitive_at(end)) else ' '
        elif sensitive_at(start) and ('\t' in space or len(space) >= 3):
            replacement = space
        else:
            replacement = ' '
        add(start, end, replacement, 'whitespace')

    edits.sort(key=lambda item: item['start'])
    return apply_normalization_edits(raw, edits), edits
