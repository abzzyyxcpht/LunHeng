"""Validate reversible PDF-text derivations without sending raw sidecars to LLMs."""
import hashlib
import re
from prototype.pdf_text import NORMALIZATION_METHOD,normalize_pdf_text,apply_normalization_edits,restore_pdf_text


def word_location(paragraph, start=None, end=None):
    """Label a position in Word's document order, including the cell for a unique span."""
    locator = paragraph.get('locator') or {}
    if not isinstance(locator, dict):
        return ''
    if locator.get('kind') == 'docx-paragraph':
        return f"Word 第 {locator['paragraph']} 段" if type(locator.get('paragraph')) is int else 'Word 正文'
    if locator.get('kind') != 'docx-table':
        return ''
    label = f"Word 第 {locator['table']} 张表" if type(locator.get('table')) is int else 'Word 表格'
    if paragraph.get('kind') != 'table' or type(start) is not int or type(end) is not int or start >= end:
        return label
    matches = [(r, c) for r, row in enumerate(paragraph['table']['cells'], 1)
               for c, (a, b) in enumerate(row, 1) if a <= start < end <= b]
    if len(matches) == 1:
        row, column = matches[0]
        return f'{label} · 第 {row} 行第 {column} 列'
    return label

def _sha(value):return hashlib.sha256(value.encode('utf-8')).hexdigest()

def _validate_full_pdf_coverage(doc, provenance):
    """An unscoped normalized PDF must actually retain every declared page."""
    from prototype.ingest import MAX_PAGES
    paragraphs = doc.get('manuscript', {}).get('paragraphs')
    count = provenance.get('page_count')
    if (provenance.get('media_type') != 'application/pdf'
            or provenance.get('extraction_method') != 'pypdf-text-only'
            or provenance.get('page_semantics') != 'physical'
            or type(count) is not int or not 1 <= count <= MAX_PAGES
            or not isinstance(paragraphs, list) or not paragraphs
            or type(provenance.get('paragraph_count')) is not int
            or provenance['paragraph_count'] != len(paragraphs)):
        raise ValueError('完整PDF的物理页数、段落数量或提取来源不一致')
    ids, pages, locations = set(), set(), set()
    for paragraph in paragraphs:
        if not isinstance(paragraph, dict):
            raise ValueError('完整PDF的段落结构无效')
        pid, page, locator = paragraph.get('id'), paragraph.get('page'), paragraph.get('locator')
        if (not isinstance(pid, str) or not pid.strip() or pid in ids
                or type(page) is not int or not 1 <= page <= count
                or not isinstance(locator, dict) or locator.get('kind') != 'pdf-extracted-text'
                or type(locator.get('page')) is not int or locator['page'] != page
                or type(locator.get('paragraph')) is not int or locator['paragraph'] < 1):
            raise ValueError('完整PDF的段落编号或物理页码定位无效')
        location = (page, locator['paragraph'])
        if location in locations:
            raise ValueError('完整PDF的段落物理位置重复')
        ids.add(pid)
        pages.add(page)
        locations.add(location)
    if pages != set(range(1, count + 1)):
        raise ValueError('完整PDF来源声明的全部物理页未包含在当前材料中')


def validate_provenance(doc,provenance):
    from prototype.scope_validation import validate_review_scope
    validate_review_scope(doc,provenance,require_provenance=True)
    if provenance is None:return
    if not isinstance(provenance,dict):raise ValueError('来源记录必须为对象')
    if not isinstance(provenance.get('filename'),str) or not re.fullmatch('[0-9a-f]{64}',provenance.get('sha256','')):
        raise ValueError('来源文件名或SHA-256无效')
    sources=provenance.get('text_sources')
    if sources is None:
        has_normalized_locators = any(
            isinstance(paragraph, dict) and isinstance(paragraph.get('locator'), dict)
            and any(field in paragraph['locator'] for field in
                    ('normalization_method', 'raw_sha256', 'normalized_sha256'))
            for paragraph in doc.get('manuscript', {}).get('paragraphs', []))
        if provenance.get('normalization_method') or has_normalized_locators:
            raise ValueError('规范化来源缺少原始文字侧记录')
        if provenance.get('media_type')=='application/pdf' and doc.get('review_scope') is None:
            _validate_full_pdf_coverage(doc,provenance)
        return
    if doc.get('review_scope') is None:
        _validate_full_pdf_coverage(doc, provenance)
    paragraphs={p['id']:p for p in doc['manuscript']['paragraphs']}
    if provenance.get('normalization_method')!=NORMALIZATION_METHOD or not isinstance(sources,list) or len(sources)!=len(paragraphs):
        raise ValueError('PDF规范化版本或原段落数量不一致')
    seen=set()
    for source in sources:
        if not isinstance(source,dict) or not isinstance(source.get('paragraph_id'),str):raise ValueError('PDF文字来源结构无效')
        pid=source['paragraph_id']
        if pid in seen or pid not in paragraphs:raise ValueError('PDF文字来源段落重复或不存在')
        seen.add(pid)
        raw=source.get('raw_text')
        if not isinstance(raw,str) or source.get('normalization_method')!=NORMALIZATION_METHOD:
            raise ValueError('PDF原始提取文字或规范化方法无效')
        text,edits=normalize_pdf_text(raw)
        paragraph=paragraphs[pid];locator=paragraph.get('locator',{})
        if (text!=paragraph['text'] or source.get('raw_sha256')!=_sha(raw)
                or source.get('normalized_sha256')!=_sha(text) or source.get('normalization_edits')!=edits
                or locator.get('raw_sha256')!=_sha(raw) or locator.get('normalized_sha256')!=_sha(text)
                or locator.get('normalization_method')!=NORMALIZATION_METHOD
                or apply_normalization_edits(raw,edits)!=text or restore_pdf_text(text,edits)!=raw):
            raise ValueError('PDF原始文字、规范化编辑或当前材料哈希不一致')
