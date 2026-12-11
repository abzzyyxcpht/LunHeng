"""Table paragraphs: a grid of cell strings rendered to text with exact offsets.

A table read from LaTeX or Markdown becomes one paragraph whose ``text`` is a
plain rendering of the table (a heading line, then one line per row, cells
joined by `` | ``). The ``table`` field maps every grid position to the
character range of its cell inside that text, so a reader can check each cell
against the text on screen, and a span anchor into a table is verified exactly
like one into prose. A cell spanning several columns, or carried down by a
LaTeX multirow, points at the one range it was rendered in.

Nothing here interprets numbers or headers; ``claim_ledger`` does that.
"""
from __future__ import annotations

import re

TABLE_KIND = 'table'
SEPARATOR = ' | '
MAX_TABLE_ROWS = 500
MAX_TABLE_COLUMNS = 40

# A cell that is a reported number: value, optional percent sign, optional spread,
# optional K/M/B scale, optional footnote marks and an optional parenthesised change.
NUMERIC_CELL = re.compile(
    r'^\s*(?P<m>\d+(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+)\s*(?P<pct>[%％])?'
    r'(?:\s*(?:±|\+/-|\+/−)\s*(?P<u>\d+(?:\.\d+)?)\s*(?P<pct2>[%％])?)?'
    r'\s*(?P<k>[KMB](?![A-Za-z]))?\s*(?P<mark>[*†‡§¶✓]+)?'
    r'(?:\s*[(（]\s*[+\-−↑↓]\s*\d+(?:\.\d+)?\s*[%％]?\s*[)）])?\s*$')


CARRY = '^'


def render_table(heading, rows, *, literal_cells=False):
    """Render rows of (text, span) cells; return (text, cells) with per-column offsets.

    ``rows`` is a list of rows; each row is a list of ``(cell_text, span)``
    tuples, where ``span`` is the number of columns the cell covers. A cell
    whose text is ``CARRY`` continues the cell above it (a LaTeX multirow): it is
    rendered empty and points at the range of the cell it continues. Cell text
    is rendered on one line, with any ``|`` shown as ``/``. With literal_cells,
    already single-line Word cell text is kept exactly, including pipes and carets.
    """
    width = max((sum(span for _, span in row) for row in rows), default=0)
    lines, cells, offset = [heading], [], len(heading) + 1
    for r, row in enumerate(rows):
        parts, positions, cursor = [], [], offset
        for text, span in row:
            if text == CARRY and not literal_cells:
                for _ in range(span):
                    column = len(positions)
                    above = cells[r - 1][column] if r and column < len(cells[r - 1]) else None
                    positions.append(above or [cursor, cursor])
                parts.append('')
            else:
                clean = text if literal_cells else re.sub(r'\s+', ' ', text.replace('|', '/')).strip()
                parts.append(clean)
                positions.extend([[cursor, cursor + len(clean)] for _ in range(span)])
            cursor += len(parts[-1]) + len(SEPARATOR)
        line = SEPARATOR.join(parts)
        end = offset + len(line)
        positions.extend([[end, end] for _ in range(width - len(positions))])
        lines.append(line)
        cells.append(positions)
        offset = end + 1
    return '\n'.join(lines), cells


def validate_table(paragraph):
    """Check a table paragraph's structure; return the grid of cell strings.

    Raises ValueError when offsets leave the text, rows differ in width, or the
    header and label counts do not fit the grid.
    """
    text, table = paragraph.get('text'), paragraph.get('table')
    if not isinstance(table, dict) or not isinstance(text, str):
        raise ValueError('表格段落必须有 table 对象和 text 字符串')
    cells = table.get('cells')
    if (not isinstance(cells, list) or not cells or len(cells) > MAX_TABLE_ROWS
            or not all(isinstance(row, list) for row in cells)):
        raise ValueError(f'表格 cells 必须为 1 到 {MAX_TABLE_ROWS} 行的二维数组')
    width = len(cells[0])
    if not 1 <= width <= MAX_TABLE_COLUMNS or any(len(row) != width for row in cells):
        raise ValueError(f'表格每行列数必须相同，且为 1 到 {MAX_TABLE_COLUMNS} 列')
    grid = []
    for row in cells:
        values = []
        for position in row:
            if (not isinstance(position, list) or len(position) != 2
                    or any(type(x) is not int for x in position)
                    or not 0 <= position[0] <= position[1] <= len(text)
                    or '\n' in text[position[0]:position[1]]):
                raise ValueError('表格单元格位置必须是 text 内同一行的 [起, 止) 整数区间')
            values.append(text[position[0]:position[1]])
        grid.append(values)
    header_rows, label_columns = table.get('header_rows'), table.get('label_columns')
    if type(header_rows) is not int or not 0 <= header_rows < len(cells):
        raise ValueError('表格 header_rows 必须为小于行数的非负整数')
    if type(label_columns) is not int or not 0 <= label_columns < width:
        raise ValueError('表格 label_columns 必须为小于列数的非负整数')
    for field in ('caption', 'label', 'number'):
        if table.get(field) is not None and not isinstance(table[field], str):
            raise ValueError(f'表格 {field} 必须为字符串')
    source_cells = table.get('source_cells')
    if source_cells is not None:
        if len(source_cells) != len(cells) or any(len(row) != width for row in source_cells):
            raise ValueError('表格来源位置必须与单元格网格一致')
        for row in source_cells:
            for origin in row:
                if origin is not None and (
                        not isinstance(origin, dict)
                        or not isinstance(origin.get('source_path'), str)
                        or not isinstance(origin.get('source_sha256'), str)
                        or type(origin.get('line_start')) is not int
                        or type(origin.get('line_end')) is not int
                        or not 1 <= origin['line_start'] <= origin['line_end']):
                    raise ValueError('表格来源文件、哈希和行范围无效')
    return grid


def numeric_cell(text):
    """The match of a cell that holds one reported number, else None."""
    return NUMERIC_CELL.match(text) if text and len(text) <= 60 else None


def guess_layout(grid, header_rows=None):
    """Header rows and leading label columns for a grid of cell strings.

    ``header_rows`` given by the source (a rule under the first rows) is kept;
    otherwise the leading rows without any number count as header. Label
    columns are the leading columns with no number in any body row.
    """
    if header_rows is None:
        header_rows = 0
        for row in grid[:-1]:
            if any(numeric_cell(cell) for cell in row):
                break
            header_rows += 1
        header_rows = min(header_rows, 3)
    width = len(grid[0]) if grid else 0
    labels = 0
    for c in range(width - 1):
        body = [row[c] for row in grid[header_rows:]]
        if any(numeric_cell(cell) for cell in body) or not any(cell.strip() for cell in body):
            break
        labels += 1
    return header_rows, labels


def table_paragraph(pid, number, caption, label, rows, header_rows, locator, *, literal_cells=False, heading=None,
                    source_cells=None):
    """Build a table paragraph from rendered rows; header and label counts are guessed if None."""
    if heading is None:
        heading = f'表 {number}' + (f'　{caption}' if caption else '')
    text, cells = render_table(heading, rows, literal_cells=literal_cells)
    grid = [[text[a:b] for a, b in row] for row in cells]
    header_rows, label_columns = guess_layout(grid, header_rows)
    if header_rows >= len(cells):
        header_rows = max(0, len(cells) - 1)
    paragraph = {'id': pid, 'kind': TABLE_KIND, 'text': text, 'page': locator.get('page', 1),
                 'table': {'number': str(number), 'caption': caption or '', 'label': label,
                           'header_rows': header_rows, 'label_columns': label_columns, 'cells': cells},
                 'locator': locator}
    if label is None:
        del paragraph['table']['label']
    if source_cells is not None:
        width = len(cells[0])
        if (len(source_cells) != len(cells)
                or any(len(row) > width for row in source_cells)):
            raise ValueError('表格来源位置必须与单元格网格一致')
        source_cells = [list(row) + [None] * (width - len(row)) for row in source_cells]
        paragraph['table']['source_cells'] = source_cells
    validate_table(paragraph)
    return paragraph


_MD_DELIMITER = re.compile(r'^\s*\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)*\|?\s*$')
_MD_CAPTION = re.compile(r'^\s*(?:\*\*|__)?\s*(?:Table|Tab\.|表)\s*(\d+[A-Za-z]?)\s*(?:\*\*|__)?\s*[:：.．]?\s*(.*)$', re.I)


def _md_cells(line):
    """Split a Markdown table row on unescaped pipes; strip outer pipes and inline marks."""
    body = line.strip()
    if body.startswith('|'):
        body = body[1:]
    if body.endswith('|') and not body.endswith('\\|'):
        body = body[:-1]
    cells = [cell.replace('\\|', '/') for cell in re.split(r'(?<!\\)\|', body)]
    return [markdown_inline(cell) for cell in cells]


def markdown_inline(text):
    """Plain text of a Markdown table cell or caption: emphasis, code and line-break tags removed."""
    text = re.sub(r'<br\s*/?>', ' ', text, flags=re.I)
    text = re.sub(r'`([^`]*)`', r'\1', text)
    for mark in (r'\*\*', '__', r'\*'):
        text = re.sub(rf'{mark}(?=\S)(.+?)(?<=\S){mark}', r'\1', text)
    text = re.sub(r'(?<![A-Za-z0-9])_(?=\S)(.+?)(?<=\S)_(?![A-Za-z0-9])', r'\1', text)
    return re.sub(r'\s+', ' ', text).strip()


def markdown_table_blocks(lines):
    """Find pipe tables in Markdown lines.

    Returns a list of dicts with the 0-based ``start``/``end`` line indexes of
    the table (inclusive of a caption line consumed directly above it), the
    caption, its number when the caption gives one, and the rows of cells.
    """
    blocks, index = [], 0
    while index < len(lines) - 1:
        header, delimiter = lines[index], lines[index + 1]
        # GitHub-flavoured tables: a pipe in both rows and one delimiter cell per header cell.
        if ('|' not in header or '|' not in delimiter or not _MD_DELIMITER.match(delimiter)
                or len(_md_cells(header)) != len(_md_cells(delimiter))):
            index += 1
            continue
        end = index + 2
        while end < len(lines) and '|' in lines[end] and lines[end].strip():
            end += 1
        start, caption, number = index, '', None
        # A caption is a "Table N" line directly above the table, or separated by one blank line.
        for above in (index - 1, index - 2):
            if above < 0 or (above == index - 2 and lines[index - 1].strip()):
                continue
            found = _MD_CAPTION.match(lines[above])
            if found and lines[above].strip():
                start, number, caption = above, found.group(1), markdown_inline(found.group(2))
                break
            if lines[above].strip():
                break
        rows = [_md_cells(header)] + [_md_cells(line) for line in lines[index + 2:end]]
        blocks.append({'start': start, 'end': end - 1, 'header_line': index, 'caption': caption,
                       'number': number, 'rows': rows})
        index = end
    return blocks
