"""In-memory ingestion. No uploads are saved and no manuscript is transmitted.

PDF extraction is text-only, not OCR. Empty/nonextractable pages are rejected
instead of claiming the whole PDF was read. Paragraph boundaries need review.

LaTeX sources and Markdown pipe tables are read structurally: a table becomes
one paragraph with ``kind: 'table'`` whose cells keep exact offsets into its
rendered text (see ``tables``), so table numbers can be checked against prose.
"""
from __future__ import annotations

import csv
import hashlib
import io
import re
import unicodedata
from pathlib import PurePath

try:
    from .references import normalize_doi
    from .tables import markdown_table_blocks, table_paragraph
except ImportError:
    from references import normalize_doi
    from tables import markdown_table_blocks, table_paragraph

MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_PAGES = 100
MAX_TEXT_CHARS = 100000
MAX_PROJECT_TEXT_CHARS = 600000
MAX_ROWS = 10000
DOI_PATTERN = re.compile(r'\b10\.\d{4,9}/[^\s<>"\u201c\u201d\u3002\uff0c\uff1b\uff09]+', re.I)


def _filename(filename):
    if (not isinstance(filename, str) or not filename.strip() or len(filename) > 240
            or any(c in filename for c in '/\\:') or filename.startswith('.')
            or any(ord(c) < 32 for c in filename)):
        raise ValueError('文件名必须是普通文件名，不得包含路径、盘符或控制字符')
    extension = PurePath(filename).suffix.lower()
    if extension not in ('.txt', '.md', '.pdf', '.tex', '.docx', '.zip'):
        raise ValueError('支持 Word（.docx）、UTF-8 TXT、Markdown、LaTeX 源文件/源工程（.tex/.zip）和文字型 PDF 格式')
    return extension


def _markdown_fences(lines):
    """Yield [start, end) line ranges for backtick and tilde fences, including unclosed blocks."""
    fence_pattern = re.compile(r'^ {0,3}(`{3,}|~{3,})(.*)$')
    start = 0
    while start < len(lines):
        found = fence_pattern.match(lines[start])
        if not found or (found[1][0] == '`' and '`' in found[2]):
            start += 1
            continue
        marker = found[1]
        closing = re.compile(rf' {{0,3}}{marker[0]}{{{len(marker)},}}[ \t]*')
        end = next((i + 1 for i in range(start + 1, len(lines)) if closing.fullmatch(lines[i])), len(lines))
        yield start, end
        start = end


def _markdown_paragraphs(text):
    """Keep code examples visible while parsing tables and claims only outside fences."""
    lines = text.replace('\r\n', '\n').replace('\r', '\n').split('\n')
    masked, code = list(lines), []
    for start, end in _markdown_fences(lines):
        masked[start:end] = [''] * (end - start)
        code.append({'id': f'PG1-C{len(code) + 1}', 'kind': 'code', 'page': 1,
                     'text': '\n'.join(lines[start:end]),
                     'locator': {'kind': 'text-lines', 'page': 1, 'line_start': start + 1, 'line_end': end}})
    blocks = markdown_table_blocks(masked)
    if not code and not blocks:
        return _paragraphs(text, 1)
    for block in blocks:
        for index in range(block['start'], block['end'] + 1):
            masked[index] = ''
    prose = _paragraphs('\n'.join(masked), 1)
    tables = []
    for number, block in enumerate(blocks, 1):
        rows = [[(cell, 1) for cell in row] for row in block['rows']]
        locator = {'kind': 'markdown-table', 'page': 1, 'table': number,
                   'line_start': block['start'] + 1, 'line_end': block['end'] + 1}
        tables.append(table_paragraph(f'PG1-T{number}', block['number'] or str(number), block['caption'], None,
                                      rows, 1, locator))
    return sorted(prose + code + tables, key=lambda p: p['locator']['line_start'])


def _latex_document(text, *, project=None):
    """把单文件或安全工程转换结果映射为现有稿件段落结构。"""
    from .latex_import import MAX_SOURCE_CHARS, convert, convert_project
    if project is None and len(text) > MAX_SOURCE_CHARS:
        raise ValueError(f'LaTeX 源文件超过 {MAX_SOURCE_CHARS} 字符限制')
    title, blocks, notes = convert_project(project) if project is not None else convert(text)
    paragraphs, counters = [], {'prose': 0, 'heading': 0, 'table': 0, 'reference': 0}
    prefix = {'prose': 'P', 'caption': 'P', 'heading': 'H', 'table': 'T', 'reference': 'B'}
    for block in blocks:
        kind = 'prose' if block['kind'] == 'caption' else block['kind']
        counters[kind] += 1
        pid = f"PG1-{prefix[kind]}{counters[kind]}"
        locator = {'kind': 'tex-table' if kind == 'table' else 'tex-lines', 'page': 1,
                   'line_start': block['line_start'], 'line_end': block['line_end']}
        if project is not None:
            for field in ('source_path', 'source_sha256', 'source_ranges', 'source_excerpt'):
                if field in block:
                    locator[field] = block[field]
        if kind == 'table':
            locator['table'] = counters['table']
            paragraphs.append(table_paragraph(pid, block['number'], block['caption'], block.get('label'),
                                              block['rows'], block['header_rows'], locator,
                                              source_cells=block.get('source_cells')))
            continue
        locator['paragraph'] = counters[kind]
        paragraph = {'id': pid, 'text': block['text'], 'page': 1, 'locator': locator}
        if kind == 'heading':
            paragraph.update(kind='heading', level=block['level'])
        elif kind == 'reference':
            paragraph['kind'] = 'reference'
        elif block['kind'] == 'caption':
            paragraph['kind'] = 'caption'
        paragraphs.append(paragraph)
    warnings = ['LaTeX 源文件只作为文本读取，未编译、未执行任何命令；只替换无参数的文字宏（如 \\newcommand{\\ours}{XNet}），'
                '其余命令保留花括号内文字或丢弃。段落、章节和参考文献条目保留源文件行号，请对照编译后的 PDF 复核。',
                '表格按表头读出指标、数据划分与单位，按首列读出方法或数据集名；合并单元格已展开到所覆盖的各列。'
                '表头措辞读不出时，该单元格不参与比较。']
    dropped_math = sum(count for name, count in notes['dropped'].items()
                       if name == 'display-math' or name.startswith(('equation', 'align', 'gather', 'multline',
                                                                      'eqnarray', 'displaymath', 'flalign')))
    if dropped_math:
        warnings.append(f'{dropped_math} 处行间公式以“［公式］”占位，不读取其中的数字。')
    if notes['includes_not_followed']:
        warnings.append(f"源文件含 {notes['includes_not_followed']} 处 \\input/\\include，未读取被引用的文件；"
                        '请先合并为单个 .tex（例如 latexpand）再导入。')
    if project is not None:
        warnings.append(f"已安全读取 {len(project['sources'])} 个源文件，跟随 {len(project['includes'])} 处引用；"
                        '所有位置均保留来源文件、文件哈希和行范围。')
    if notes['bibliography_file_not_read']:
        warnings.append('参考文献来自单独的 .bib 文件，未随源文件读取；其中的 DOI 不会被提取。')
    if notes['unknown']:
        names = '、'.join('\\' + name for name in list(notes['unknown'])[:8])
        warnings.append(f"有 {len(notes['unknown'])} 种未识别的命令，只保留了其花括号参数中的文字：{names}"
                        + ('…' if len(notes['unknown']) > 8 else '') + '。')
    if not notes['has_document_environment']:
        warnings.append('未找到 \\begin{document}，已把全文当作正文读取。')
    return title, paragraphs, warnings, notes


def _paragraphs(text, page, pdf=False):
    lines = text.replace('\r\n', '\n').replace('\r', '\n').split('\n')
    groups, start, pending = [], 1, []
    for number, line in enumerate(lines + [''], 1):
        if line.strip():
            if not pending:
                start = number
            pending.append(line)
        elif pending:
            index = len(groups) + 1
            groups.append({'id': f'PG{page}-P{index}', 'text': '\n'.join(pending).strip(),
                           'page': page,
                           'locator': {'kind': 'pdf-extracted-text' if pdf else 'text-lines',
                                       'page': page, 'paragraph': index,
                                       'line_start': start, 'line_end': number - 1}})
            pending = []
    return groups


def _matched_pdf_title(raw, first_page):
    """Accept a readable /Title only if whole lines near the top of page one corroborate it."""
    if not isinstance(raw, str) or len(raw) > 512 or any(
            unicodedata.category(c).startswith('C') and c not in '\t\r\n' for c in raw):
        return None
    title = ' '.join(raw.split())
    if not 1 <= len(title) <= 200 or not any(c.isalpha() for c in title):
        return None
    if re.search(r'�|锟斤拷|Ã[\x80-\xbf]|Â[\x80-\xbf]|â€|\.(?:pdf|docx?|tex|odt)$', title, re.I):
        return None
    if re.fullmatch(r'(?:untitled(?: document)?|document|title|paper|manuscript|unknown|no title|'
                    r'无标题|未命名(?:文档)?|文档|标题)[\s_-]*\d*', title.strip('() '), re.I):
        return None

    def key(text):
        return ''.join(unicodedata.normalize('NFKC', text).casefold().split())

    needle = key(title)
    header, boundaries = '', {0}
    for line in first_page[:4000].splitlines()[:32]:
        part = key(line)
        if part in ('abstract', '摘要', 'introduction', '引言', '绪论'):
            break
        header += part
        boundaries.add(len(header))
    if any(start + len(needle) in boundaries and header.startswith(needle, start) for start in boundaries):
        return title
    return None


def _pdf_pages(content, *, metadata=None):
    if not content.startswith(b'%PDF-'):
        raise ValueError('文件不是有效 PDF（缺少 PDF 文件头）')
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise ValueError('文字 PDF 导入需要 pypdf；当前环境未安装，请改用 UTF-8 TXT/MD') from exc
    try:
        reader = PdfReader(io.BytesIO(content), strict=True)
        if reader.is_encrypted:
            raise ValueError('拒绝加密 PDF；请提供未加密的文字版本')
        count = len(reader.pages)
        if not 1 <= count <= MAX_PAGES:
            raise ValueError('PDF 页数必须为 1 到 100 页')
        pages, length = [], 0
        for number, page in enumerate(reader.pages, 1):
            text = page.extract_text() or ''
            if not text.strip():
                raise ValueError(f'PDF 第 {number} 页无可提取文字，可能为扫描或空白页；未完成读取，请先 OCR 或提供文字版本')
            length += len(text)
            if length > MAX_TEXT_CHARS:
                raise ValueError('PDF 提取文本超过 100000 字符限制')
            pages.append(text)
        if metadata is not None:
            # Optional PDF Info can itself be damaged even when every page is readable.
            try:
                info = reader.metadata
                raw_title = info.title if info else None
            except Exception:
                raw_title = None
            metadata['title'] = _matched_pdf_title(raw_title, pages[0])
        return pages
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError('PDF 解析失败：文件损坏、格式不支持或无法提取文字') from exc


def ingest_document(filename: str, content: bytes, *, reviewed_pdf=None) -> dict:
    """Return {document, warnings, provenance}; invalid uploads raise ValueError."""
    extension = _filename(filename)
    if not isinstance(content, bytes):
        raise ValueError('文件内容必须为 bytes')
    if not content:
        raise ValueError('文件内容为空')
    if len(content) > MAX_FILE_BYTES:
        raise ValueError('文件大小超过 10 MiB 限制')
    file_hash = hashlib.sha256(content).hexdigest()
    if reviewed_pdf is not None:
        if (extension != '.pdf' or not isinstance(reviewed_pdf, dict) or set(reviewed_pdf) != {'sha256', 'title'}
                or not isinstance(reviewed_pdf['title'], str) or not reviewed_pdf['title']):
            raise ValueError('补充全文需要已审 PDF 的文件校验值及稿件标题。')
        if reviewed_pdf['sha256'] != file_hash:
            raise ValueError('所选文件与已审 PDF 的 SHA-256 不一致。')
    latex, word, extra_warnings = None, None, []
    latex_project = None
    pdf_metadata = {}
    if extension == '.docx':
        from .docx_import import DOCX_MIME, read_docx
        word = read_docx(content, max_text_chars=MAX_TEXT_CHARS, max_blocks=MAX_ROWS)
        method, media_type = 'docx-body-xml', DOCX_MIME
        extra_warnings = word[2]
        pages = []
    elif extension == '.pdf':
        pages = _pdf_pages(content, metadata=pdf_metadata)
        method, media_type = 'pypdf-text-only', 'application/pdf'
    elif extension == '.zip':
        from .latex_project import load_latex_project
        latex_project = load_latex_project(filename, content)
        latex = _latex_document(None, project=latex_project)
        pages = []
        method, media_type = 'latex-source-project', 'application/zip'
        extra_warnings = latex[2]
    elif extension == '.tex':
        try:
            source = content.decode('utf-8-sig')
        except UnicodeDecodeError as exc:
            raise ValueError('LaTeX 源文件必须使用 UTF-8 编码') from exc
        if any(ord(c) < 32 and c not in '\r\n\t\f' for c in source):
            raise ValueError('LaTeX 源文件含二进制或不支持的控制字符')
        latex = _latex_document(source)
        pages = [source]
        method, media_type = 'latex-source-text', 'application/x-tex'
        extra_warnings = latex[2]
    else:
        try:
            text = content.decode('utf-8-sig')
        except UnicodeDecodeError as exc:
            raise ValueError('文本必须使用 UTF-8 编码') from exc
        if any(ord(c) < 32 and c not in '\r\n\t' for c in text):
            raise ValueError('文本含二进制或不支持的控制字符')
        if not text.strip():
            raise ValueError('文件没有可读取的文本')
        if len(text) > MAX_TEXT_CHARS:
            raise ValueError('文本超过 100000 字符限制')
        pages = [text]
        method, media_type = 'utf8-text', 'text/markdown' if extension == '.md' else 'text/plain'
    if word is not None:
        paragraphs = word[1]
    elif latex is not None:
        paragraphs = latex[1]
    elif extension == '.md':
        paragraphs = _markdown_paragraphs(pages[0])
    else:
        paragraphs = [p for number, text in enumerate(pages, 1)
                      for p in _paragraphs(text, number, extension == '.pdf')]
    if len(paragraphs) > MAX_ROWS:
        raise ValueError('段落超过 10000 条限制')
    if not paragraphs:
        raise ValueError('文件没有可读取的段落')
    latex_limit = MAX_PROJECT_TEXT_CHARS if latex_project is not None else MAX_TEXT_CHARS
    if latex is not None and sum(len(p['text']) for p in paragraphs) > latex_limit:
        raise ValueError(f'LaTeX 转换后的文本超过 {latex_limit} 字符限制')
    if word is not None and sum(len(p['text']) for p in paragraphs) > MAX_TEXT_CHARS:
        raise ValueError('Word 正文和表格超过 100000 字符限制')
    # Capture the extracted first line before prose wrapping can join it to body
    # text. TXT/MD preserve their existing text and title behavior unchanged.
    title = paragraphs[0]['text'].splitlines()[0].lstrip('# ').strip()[:200]
    if latex is not None:
        title = latex[0][:200] or title
    if word is not None:
        first_lines = (line.strip() for p in paragraphs if p.get('kind') != 'table'
                       for line in p['text'].splitlines() if line.replace('［对象］', '').strip())
        title = (word[0] or next(first_lines, PurePath(filename).stem))[:200]
    text_sources = []
    if extension == '.pdf':
        from .pdf_text import NORMALIZATION_METHOD, normalize_pdf_text
        first_line_title = normalize_pdf_text(title)[0] or PurePath(filename).stem
        metadata_title = pdf_metadata.get('title')
        title = metadata_title or first_line_title
        # Pre-metadata reviews bound the first extracted line. Only select a title
        # we independently obtained from these exact file bytes.
        if reviewed_pdf is not None and reviewed_pdf['title'] != title:
            if reviewed_pdf['title'] != first_line_title:
                raise ValueError('已审稿件标题与原 PDF 的首页首行及可核对的元数据题名均不一致。')
            title = first_line_title
        for paragraph in paragraphs:
            raw = paragraph['text']
            normalized, edits = normalize_pdf_text(raw)
            raw_hash = hashlib.sha256(raw.encode('utf-8')).hexdigest()
            normalized_hash = hashlib.sha256(normalized.encode('utf-8')).hexdigest()
            paragraph['text'] = normalized
            paragraph['locator'].update(normalization_method=NORMALIZATION_METHOD,
                                         raw_sha256=raw_hash, normalized_sha256=normalized_hash)
            text_sources.append({'paragraph_id': paragraph['id'], 'raw_text': raw,
                                 'raw_sha256': raw_hash, 'normalized_sha256': normalized_hash,
                                 'normalization_method': NORMALIZATION_METHOD, 'normalization_edits': edits})
        if sum(len(paragraph['text']) for paragraph in paragraphs) > MAX_TEXT_CHARS:
            raise ValueError('PDF 规范化文本超过 100000 字符限制')
    references = []
    for paragraph in paragraphs:
        if paragraph.get('kind') == 'code':
            continue
        seen = set()
        for match in DOI_PATTERN.finditer(paragraph['text']):
            try:
                doi = normalize_doi(match.group())
            except ValueError:
                continue
            if doi in seen:
                continue
            seen.add(doi)
            references.append({'id': f'R{len(references) + 1}', 'doi': doi,
                               'paragraph_id': paragraph['id']})
    if len(references) > MAX_ROWS:
        raise ValueError('提取引用超过 10000 条限制')
    provenance = {'filename': filename, 'sha256': file_hash,
                  'size_bytes': len(content), 'media_type': media_type, 'extraction_method': method,
                  'page_count': len(pages), 'page_semantics': 'physical' if extension == '.pdf' else 'logical-single-page',
                  'text_char_count': sum(len(t) for t in pages), 'paragraph_count': len(paragraphs)}
    if word is not None or latex_project is not None:
        del provenance['page_count']
        provenance.update(page_semantics='document-order' if word is not None else 'source-files',
                          text_char_count=sum(len(p['text']) for p in paragraphs))
    if extension == '.pdf':
        provenance.update(normalization_method=NORMALIZATION_METHOD, text_sources=text_sources,
                          normalized_text_char_count=sum(len(paragraph['text']) for paragraph in paragraphs),
                          normalization_scope='paragraph text only; original extraction order retained; no layout reconstruction')
    tables = sum(paragraph.get('kind') == 'table' for paragraph in paragraphs)
    if tables:
        provenance['table_count'] = tables
    if latex is not None:
        notes = latex[3]
        provenance.update(derived_text_char_count=sum(len(paragraph['text']) for paragraph in paragraphs),
                          latex_reading={'macros_substituted': notes['macros_substituted'],
                                         'dropped': notes['dropped'], 'unknown_commands': notes['unknown'],
                                         'includes_not_followed': notes['includes_not_followed'],
                                         'bibliography_file_not_read': notes['bibliography_file_not_read']},
                          derivation_scope='LaTeX source read as text; never compiled or executed; '
                                           'source line ranges kept per block')
        if latex_project is not None:
            provenance['latex_reading'].update(
                source_files=notes['source_files'], includes=latex_project['includes'],
                project_main=latex_project['main'], includes_followed=notes['includes_followed'])
            provenance['derivation_scope'] = ('LaTeX ZIP project read as in-memory UTF-8 text; includes followed '
                                              'inside the archive; source files, hashes and line ranges retained')
    document = {'manuscript': {'title': title or PurePath(filename).stem,
                               'claim_scope': 'unspecified', 'paragraphs': paragraphs},
                'experiment': {}, 'references': references}
    title_source = '源文件 \\title' if latex is not None and latex[0] else '首行'
    if word is not None:
        title_source = 'Word 文档标题样式' if word[0] else ('文件名' if paragraphs[0].get('kind') == 'table' else '首段')
    if pdf_metadata.get('title') == title:
        title_source = '与首页文字核对过的 PDF 元数据 /Title'
    warnings = ['自动段落边界和 DOI 提取需人工复核；标题取' + title_source + '，'
                + '未自动判断主张范围或原稿报告值。',
                '未导入实验数据；请上传 CSV 并由作者填写 reported_accuracy、claim_scope 和来源站点。']
    warnings.extend(extra_warnings)
    if tables and extension == '.md':
        warnings.append(f'已识别 {tables} 个 Markdown 表格；表格按表头读出指标、数据划分与单位，按首列读出方法或数据集名。')
    if extension == '.md' and any(p.get('kind') == 'code' for p in paragraphs):
        warnings.append('代码围栏内的内容按原样显示，其中的数字和 DOI 不参与规则核查。')
    if extension == '.pdf':
        warnings.append('仅提取 PDF 文字层，未做 OCR；分栏阅读顺序、公式、图表与版面坐标未验证。')
        warnings.append('PDF 逐字引文仅对应规范化文本，须核对原 PDF；原始提取文本、哈希和可逆编辑记录保存在 provenance，未发送给模型。')
        warnings.append('规范化只处理普通正文空白、7类拉丁连字和有同段完整词依据的行尾断词；有歧义的连字符保留。表格、数字行和可见分栏间隔不自动合并；此规则不能证明阅读顺序或语义正确。')
    if len(references) > 20:
        warnings.append('发现超过 20 条 DOI 引用；每次联网最多查询 20 个不同 DOI。')
    return {'document': document, 'warnings': warnings, 'provenance': provenance}


def parse_experiment_csv(text: str) -> dict:
    """Parse id,split,y_true,y_pred. Never invent reported_accuracy or scope."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError('CSV 内容为空或不是文本')
    if len(text.encode('utf-8')) > MAX_FILE_BYTES:
        raise ValueError('CSV 大小超过 10 MiB 限制')
    if any(ord(c) < 32 and c not in '\r\n\t' for c in text):
        raise ValueError('CSV 含非法控制字符')
    try:
        rows = csv.reader(io.StringIO(text.lstrip('\ufeff'), newline=''), strict=True)
        header = next(rows)
        if len(header) != 4 or set(header) != {'id', 'split', 'y_true', 'y_pred'}:
            raise ValueError('CSV 表头必须恰好为 id,split,y_true,y_pred，不允许重复或额外字段')
        train, test, seen, count, ignored_labels = [], [], set(), 0, False
        for cells in rows:
            line = rows.line_num
            if not cells:
                continue
            if len(cells) != 4:
                raise ValueError(f'CSV 第 {line} 行字段数必须为 4，空标签也必须保留逗号')
            if any(c.lstrip().startswith(('=', '+', '-', '@')) for c in cells):
                raise ValueError(f'CSV 第 {line} 行含公式或公式前缀，拒绝导入')
            record = dict(zip(header, (c.strip() for c in cells)))
            identifier, split = record['id'], record['split']
            if not identifier or len(identifier) > 200 or any(ord(c) < 32 for c in identifier):
                raise ValueError(f'CSV 第 {line} 行 id 为空、过长或含控制字符')
            if identifier in seen:
                raise ValueError(f'CSV 第 {line} 行 id 重复；禁止跨 split 重复样本')
            seen.add(identifier)
            if split not in ('train', 'test'):
                raise ValueError(f'CSV 第 {line} 行 split 必须为 train 或 test')
            for name in ('y_true', 'y_pred'):
                if record[name] not in (('0', '1', '') if split == 'train' else ('0', '1')):
                    raise ValueError(f'CSV 第 {line} 行 {name} 必须为 0/1；仅 train 行允许空标签')
            if split == 'train':
                train.append(identifier)
                ignored_labels = ignored_labels or bool(record['y_true'] or record['y_pred'])
            else:
                test.append({'id': identifier, 'y_true': int(record['y_true']), 'y_pred': int(record['y_pred'])})
            count += 1
            if count > MAX_ROWS:
                raise ValueError('CSV 最多允许 10000 条数据记录')
    except (csv.Error, StopIteration) as exc:
        raise ValueError('CSV 格式异常或缺少表头') from exc
    if not count:
        raise ValueError('CSV 没有数据记录')
    warnings = ['reported_accuracy 必须由作者按原稿填写；本导入不会以复算准确率替换报告值。',
                'claim_scope 和来源站点需由作者编辑；CSV 不推断外推范围。']
    if not train:
        warnings.append('未提供 train 行，无法验证训练与测试拆分。')
    if not test:
        warnings.append('未提供 test 行，无法复算测试准确率。')
    if ignored_labels:
        warnings.append('train 标签已校验但不参与测试准确率计算，仅保留训练样本 id。')
    return {'experiment': {'train_ids': train, 'test_rows': test}, 'warnings': warnings}
