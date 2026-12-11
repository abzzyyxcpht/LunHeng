"""Read the main WordprocessingML story and ordinary tables without laying out pages."""
import io
import re
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile
import zlib

from .tables import MAX_TABLE_COLUMNS, MAX_TABLE_ROWS, table_paragraph

W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
STRICT_W = '{http://purl.oclc.org/ooxml/wordprocessingml/main}'
CT = '{http://schemas.openxmlformats.org/package/2006/content-types}'
DOCX_MIME = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
MAIN_MIME = DOCX_MIME + '.main+xml'
CAPTION = re.compile(r'^\s*(?:Table|Tab\.|表)\s*(\d+(?:[.-]\d+)*[a-z]?)(?!\w)(?:\s*[:.：．、–—-]\s*|\s+)?(.*)$', re.I | re.S)
PLAIN_CAPTION = re.compile(r'^\s*(?:Table|Tab\.|表)\s*\d+(?:[.-]\d+)*[a-z]?(?:\s*[:：．、—]\s*|[　]|\s*$)', re.I)
REVISIONS = {'ins', 'del', 'delText', 'delInstrText', 'moveFrom', 'moveTo', 'cellIns', 'cellDel', 'cellMerge',
             'moveFromRangeStart', 'moveToRangeStart', 'numberingChange', 'tblGridChange'}
OFF = {'0', 'off', 'false', 'no'}


class _BoundedTree(ET.TreeBuilder):
    def __init__(self):
        super().__init__()
        self.depth = self.nodes = 0

    def start(self, tag, attrs):
        self.depth += 1
        self.nodes += 1
        if self.depth > 100 or self.nodes > 160000:
            raise ValueError('Word 文档结构超过读取上限，请拆分稿件。')
        return super().start(tag.replace(STRICT_W, W), {k.replace(STRICT_W, W): v for k, v in attrs.items()})

    def end(self, tag):
        self.depth -= 1
        return super().end(tag.replace(STRICT_W, W))

    def doctype(self, name, pubid, system):
        raise ValueError('DOCX 的 XML 部件不能包含文档类型声明。')


def _part(package, name, limit):
    part = package.getinfo(name)
    if part.file_size > limit or part.flag_bits & 1:
        raise ValueError('DOCX 的 XML 部件过大或已加密，请拆分或另存为未加密文档。')
    with package.open(part) as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError('DOCX 的 XML 部件超过读取上限。')
    return ET.fromstring(raw, ET.XMLParser(target=_BoundedTree()))


def _val(node, path, default=''):
    child = node.find(path)
    return child.get(W + 'val', default) if child is not None else default


def _on(node):
    return node is not None and node.get(W + 'val', 'true').lower() not in OFF


class _Styles:
    def __init__(self, root):
        self.by_id = {s.get(W + 'styleId'): s for s in root.findall(W + 'style')}
        self.default_para = next((key for key, s in self.by_id.items() if s.get(W + 'type') == 'paragraph'
                                  and s.get(W + 'default', '').lower() in ('1', 'true', 'on')), '')
        defaults = root.find(f'{W}docDefaults/{W}rPrDefault/{W}rPr')
        self.default_hidden = defaults is not None and _on(defaults.find(W + 'vanish'))

    def chain(self, key):
        seen = set()
        while key and key not in seen:
            if len(seen) >= 64:
                raise ValueError('Word 样式继承过深，请改用普通段落样式后导入。')
            seen.add(key)
            style = self.by_id.get(key)
            yield key, style
            key = _val(style, W + 'basedOn') if style is not None else ''

    def hidden(self, key, default):
        for _, style in self.chain(key):
            if style is not None:
                vanish = style.find(f'{W}rPr/{W}vanish')
                if vanish is not None and _on(vanish):
                    return True
        return default

    def paragraph(self, node):
        key = _val(node, f'{W}pPr/{W}pStyle', self.default_para)
        outline = _val(node, f'{W}pPr/{W}outlineLvl')
        for style_id, style in self.chain(key):
            names = [style_id]
            if style is not None:
                names.append(_val(style, W + 'name'))
                outline = outline or _val(style, f'{W}pPr/{W}outlineLvl')
            for name in names:
                label = re.sub(r'\s+', '', name).lower()
                if label in ('title', '标题'):
                    return key, 'title', 1
                if label in ('caption', '题注'):
                    return key, 'caption', None
                match = re.fullmatch(r'(?:heading|标题)([1-9])', label)
                if match and not outline:
                    return key, 'heading', int(match[1])
        if outline in tuple(str(i) for i in range(9)):
            return key, 'heading', int(outline) + 1
        return key, None, None


class _Reader:
    def __init__(self, styles, max_text_chars):
        self.styles = styles
        self.fields = []
        self.omitted = set()
        self.has_visible_text = False
        self.max_text_chars = max_text_chars
        self.chars = self.grid_positions = 0

    def text(self, node, style):
        result = []
        hidden = self.styles.hidden(style, self.styles.default_hidden)

        def read(part):
            tag = part.tag
            if tag == W + 'r':
                rstyle = _val(part, f'{W}rPr/{W}rStyle')
                direct = part.find(f'{W}rPr/{W}vanish')
                run_hidden = _on(direct) if direct is not None else self.styles.hidden(rstyle, hidden)
                if run_hidden:
                    return
            if tag == W + 'fldChar':
                action = part.get(W + 'fldCharType')
                if action == 'begin':
                    self.fields.append(False)
                elif action == 'separate' and self.fields:
                    self.fields[-1] = True
                elif action == 'end' and self.fields:
                    self.fields.pop()
                return
            if tag in (W + 'p', W + 'r', W + 'hyperlink', W + 'fldSimple', W + 'smartTag', W + 'customXml', W + 'sdtContent'):
                for child in part:
                    read(child)
            elif tag == W + 'sdt':
                content = part.find(W + 'sdtContent')
                if content is not None and part.find(f'{W}sdtPr/{W}showingPlcHdr') is None:
                    read(content)
            elif all(self.fields):
                if tag == W + 't':
                    token = part.text or ''
                    result.append(token)
                    if token.strip():
                        self.has_visible_text = True
                elif tag in (W + 'br', W + 'cr'):
                    result.append('\n')
                elif tag in (W + 'tab', W + 'ptab'):
                    result.append('\t')
                elif tag == W + 'noBreakHyphen':
                    result.append('\u2011')
                elif tag == W + 'softHyphen':
                    result.append('\u00ad')
                elif tag.rsplit('}', 1)[-1] in ('oMath', 'oMathPara', 'drawing', 'pict', 'object', 'AlternateContent', 'sym'):
                    result.append('［对象］')
                    self.omitted.add('图形、公式或特殊字符以［对象］占位。')

        read(node)
        text = ''.join(result)
        self.chars += len(text)
        if self.chars > self.max_text_chars:
            raise ValueError(f'Word 正文和表格超过 {self.max_text_chars} 字符限制')
        return text

    def table(self, table, ordinal):
        # Non-rectangular and nested tables need Word's layout rules to assign
        # one physical cell to a grid position. Never invent missing columns.
        table_rows = table.findall(W + 'tr')
        style_key = _val(table, f'{W}tblPr/{W}tblStyle')
        if any(style is not None and any(_on(flag) for flag in style.iter(W + 'vanish'))
               for _, style in self.styles.chain(style_key)):
            return None  # Conditional table styles may hide text in selected rows or columns.
        if (not 1 <= len(table_rows) <= MAX_TABLE_ROWS or table.find(f'.//{W}tbl') is not None
                or any(table.find(f'.//{W}{tag}') is not None for tag in ('vMerge', 'hMerge', 'sdt', 'customXml'))
                or any(_val(tr, f'{W}trPr/{W}{key}', '0') != '0' for tr in table_rows for key in ('gridBefore', 'gridAfter'))):
            return None
        rows, header_rows, width = [], 0, None
        for index, tr in enumerate(table_rows):
            row = []
            for cell in tr.findall(W + 'tc'):
                span = _val(cell, f'{W}tcPr/{W}gridSpan', '1')
                if not span.isascii() or not span.isdigit() or len(span) > 2 or not 1 <= int(span) <= MAX_TABLE_COLUMNS:
                    return None
                pieces = [self.text(p, self.styles.paragraph(p)[0]) for p in cell.findall(W + 'p')]
                text = ' '.join(pieces).replace('\n', ' ')
                row.append((text, int(span)))
            columns = sum(span for _, span in row)
            if not 1 <= columns <= MAX_TABLE_COLUMNS or width is not None and width != columns:
                return None
            self.grid_positions += columns
            if self.grid_positions > 100000:
                raise ValueError('Word 表格累计超过 100000 个单元格位置，请拆分稿件。')
            width = columns
            if _on(tr.find(f'{W}trPr/{W}tblHeader')):
                if index != header_rows:
                    return None
                header_rows += 1
            rows.append(row)
        if header_rows == len(rows) or not any(text.strip() for row in rows for text, _ in row):
            return None
        return {'rows': rows, 'header_rows': header_rows or None, 'ordinal': ordinal}

    def blocks(self, parent):
        for element in parent:
            if element.tag in (W + 'p', W + 'tbl'):
                yield element
            elif element.tag == W + 'sdt':
                content = element.find(W + 'sdtContent')
                if content is not None and element.find(f'{W}sdtPr/{W}showingPlcHdr') is None:
                    yield from self.blocks(content)
            elif element.tag == W + 'customXml':
                yield from self.blocks(element)
            elif element.tag not in (W + 'sectPr', W + 'bookmarkStart', W + 'bookmarkEnd',
                                      W + 'commentRangeStart', W + 'commentRangeEnd', W + 'proofErr'):
                self.omitted.add('部分嵌入内容不属于普通正文或表格，未参与核查。')


def _table_caption(parts, i):
    candidates = []
    for step in (-1, 1):
        j, beyond = i + step, i + 2 * step
        if not 0 <= j < len(parts):
            continue
        neighbor = parts[j]
        if not neighbor or neighbor.get('kind') != 'caption':
            continue
        if 0 <= beyond < len(parts) and (parts[beyond] is None or 'rows' in parts[beyond]):
            continue  # A caption lying between two tables has no unique owner.
        found = CAPTION.match(neighbor['text'])
        if found:
            candidates.append((found.group(1), found.group(2).strip(), neighbor['locator']['paragraph']))
    return candidates[0] if len(candidates) == 1 else None


def read_docx(content, *, max_text_chars, max_blocks):
    try:
        with ZipFile(io.BytesIO(content)) as package:
            names = package.namelist()
            if len(names) > 4000 or len(set(names)) != len(names):
                raise ValueError('DOCX 部件过多或存在重名部件，请用 Word 重新另存。')
            types = _part(package, '[Content_Types].xml', 1024 * 1024)
            if not any(x.get('PartName') == '/word/document.xml' and x.get('ContentType') == MAIN_MIME
                       for x in types.findall(CT + 'Override')):
                raise ValueError('文件不含受支持的 Word DOCX 正文，请另存为 .docx。')
            document = _part(package, 'word/document.xml', 8 * 1024 * 1024)
            styles = _part(package, 'word/styles.xml', 4 * 1024 * 1024) if 'word/styles.xml' in names else ET.Element(W + 'styles')
    except (BadZipFile, KeyError, ET.ParseError, zlib.error, NotImplementedError, RuntimeError, EOFError, LookupError) as error:
        raise ValueError('DOCX 格式无法读取，请用 Word 重新另存为未加密的 .docx。') from error
    body = document.find(W + 'body')
    if document.tag != W + 'document' or body is None:
        raise ValueError('DOCX 缺少 Word 主正文。')
    for element in body.iter():
        name = element.tag.removeprefix(W)
        if name in REVISIONS or element.tag.startswith(W) and name.endswith('PrChange'):
            raise ValueError('正文中还有修订痕迹，请在 Word 中接受或拒绝修订，另存副本后导入。')
    reader = _Reader(_Styles(styles), max_text_chars)
    parts, title, warnings = [], '', []
    warnings.append('Word 按正文顺序定位段落和表格；页眉页脚、批注、脚注正文和自动列表编号未读取，也未计算排版页码。')
    pn = tn = 0
    for block in reader.blocks(body):
        if pn + tn >= max_blocks:
            raise ValueError(f'Word 正文段落和表格超过 {max_blocks} 项限制')
        if block.tag == W + 'tbl':
            tn += 1
            table = reader.table(block, tn)
            if table is None:
                warnings.append(f'Word 表 {tn} 的结构或尺寸无法可靠定位，已略过这张表；可拆成普通矩形表后重试。')
            parts.append(table)
            continue
        pn += 1
        style, kind, level = reader.styles.paragraph(block)
        text = reader.text(block, style)
        if not text.strip():
            continue
        paragraph = {'id': f'WP{pn}', 'text': text, 'locator': {'kind': 'docx-paragraph', 'paragraph': pn}}
        if kind == 'title':
            title = title or text.strip()
            kind = 'heading'
        if kind is None and PLAIN_CAPTION.match(text) and '\n' not in text:
            kind = 'caption'
        if kind:
            paragraph['kind'] = kind
        if level:
            paragraph['level'] = level
        parts.append(paragraph)
    if reader.fields:
        raise ValueError('Word 正文含未闭合的域，请在 Word 中更新域并另存后重试。')

    paragraphs = []
    for i, part in enumerate(parts):
        if part is None:
            continue
        if 'rows' not in part:
            paragraphs.append(part)
            continue
        ordinal = part['ordinal']
        locator = {'kind': 'docx-table', 'table': ordinal}
        number, caption = str(ordinal), ''
        source = _table_caption(parts, i)
        if source:
            number, caption, locator['caption_paragraph'] = source
        # The caption already has an exact location in a separate Word paragraph.
        paragraph = table_paragraph(f'WT{ordinal}', number, caption, None, part['rows'], part['header_rows'],
                                    locator, literal_cells=True, heading=f'表 {number}')
        del paragraph['page']
        paragraphs.append(paragraph)
    if not paragraphs or not reader.has_visible_text:
        raise ValueError('Word 没有可读取的正文段落或普通表格。' + ' '.join(warnings[1:2]))
    if tn:
        warnings.append('多段或换行单元格按一行显示，优先采用 Word 的表头标记；未标记时按单元格文字推定表头。')
    warnings.extend(sorted(reader.omitted))
    return title, paragraphs, warnings
