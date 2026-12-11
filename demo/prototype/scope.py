"""Select physical PDF pages without renumbering or mutating source material."""
from copy import deepcopy

from prototype.ingest import MAX_PAGES
from prototype.engine import validate_input
from prototype.pdf_text import NORMALIZATION_METHOD
from prototype.provenance import validate_provenance


def select_document_pages(document, provenance, start_page, end_page):
    """Require a complete normalized import; return a reversible page subset."""
    if not isinstance(document, dict) or not isinstance(provenance, dict):
        raise ValueError('范围选择需要完整 PDF 材料与来源记录，请重新导入原 PDF')
    if 'review_scope' in document or 'review_scope' in provenance:
        raise ValueError('当前材料已选择范围，请重新导入完整原 PDF 后选择页码')
    validate_input(document)
    count = provenance.get('page_count')
    if (provenance.get('media_type') != 'application/pdf'
            or provenance.get('page_semantics') != 'physical'
            or provenance.get('extraction_method') != 'pypdf-text-only'
            or provenance.get('normalization_method') != NORMALIZATION_METHOD
            or not isinstance(provenance.get('text_sources'), list)
            or type(count) is not int or not 1 <= count <= MAX_PAGES):
        raise ValueError('仅支持具有完整规范化来源的文字 PDF，请重新导入原 PDF')
    if (type(start_page) is not int or type(end_page) is not int
            or not 1 <= start_page <= end_page <= count):
        raise ValueError(f'物理页码必须为 1 到 {count} 的整数，起始页不得大于结束页')
    manuscript = document.get('manuscript')
    paragraphs = manuscript.get('paragraphs') if isinstance(manuscript, dict) else None
    if not isinstance(paragraphs, list) or not paragraphs:
        raise ValueError('完整 PDF 缺少段落，请重新导入原 PDF')
    ids, pages = set(), set()
    for paragraph in paragraphs:
        if not isinstance(paragraph, dict):
            raise ValueError('PDF 段落结构无效')
        pid, page, locator = paragraph.get('id'), paragraph.get('page'), paragraph.get('locator')
        if (not isinstance(pid, str) or not pid or pid in ids
                or type(page) is not int or not 1 <= page <= count
                or not isinstance(locator, dict) or type(locator.get('page')) is not int
                or locator.get('page') != page or locator.get('kind') != 'pdf-extracted-text'
                or not isinstance(paragraph.get('text'), str) or not paragraph['text'].strip()):
            raise ValueError('PDF 段落编号、物理页码或来源定位无效')
        ids.add(pid)
        pages.add(page)
    if pages != set(range(1, count + 1)) or provenance.get('paragraph_count') != len(paragraphs):
        raise ValueError('当前材料未包含完整 PDF 的全部物理页，请重新导入原 PDF')
    references = document.get('references', [])
    if not isinstance(references, list) or any(
            not isinstance(ref, dict) or ref.get('paragraph_id') not in ids for ref in references):
        raise ValueError('PDF 引用必须关联原稿中存在的段落')
    validate_provenance(document, provenance)
    selected, source = deepcopy(document), deepcopy(provenance)
    selected['manuscript']['paragraphs'] = [p for p in selected['manuscript']['paragraphs']
                                           if start_page <= p['page'] <= end_page]
    selected_ids = {p['id'] for p in selected['manuscript']['paragraphs']}
    selected['references'] = [r for r in selected.get('references', []) if r['paragraph_id'] in selected_ids]
    source['text_sources'] = [s for s in source['text_sources'] if s['paragraph_id'] in selected_ids]
    source['paragraph_count'] = len(selected_ids)
    source['text_char_count'] = sum(len(s['raw_text']) for s in source['text_sources'])
    source['normalized_text_char_count'] = sum(len(p['text']) for p in selected['manuscript']['paragraphs'])
    scope = {'kind': 'pdf-page-range', 'start_page': start_page, 'end_page': end_page,
             'total_pages': count, 'reviewed_pages': list(range(start_page, end_page + 1)),
             'omitted_pages': [p for p in range(1, count + 1) if not start_page <= p <= end_page],
             'source_document_hash': provenance['sha256']}
    selected['review_scope'], source['review_scope'] = deepcopy(scope), deepcopy(scope)
    validate_provenance(selected, source)
    warnings = [f'当前审查材料仅含原 PDF 物理第 {start_page}–{end_page} 页，共 {end_page - start_page + 1}/{count} 页；保留原页码和文件哈希。',
                '未覆盖页面中的内容尚不确定；当前范围内未找到证据，不代表全文未提供。实验记录保持原样，未按页码推断或删改。',
                '范围选择不自动审查、保存或调用模型。所选文字未截断；超出模型材料限制时仍会拒绝提交。']
    return {'document': selected, 'provenance': source, 'warnings': warnings}
