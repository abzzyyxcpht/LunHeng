"""Internal page-coverage consistency. This does not attest who owns the PDF."""
import re
FIELDS={'kind','start_page','end_page','total_pages','reviewed_pages','omitted_pages','source_document_hash'}

def validate_review_scope(doc,provenance=None,require_provenance=False):
    scope=doc.get('review_scope') if isinstance(doc,dict) else None
    provenance_scope=provenance.get('review_scope') if isinstance(provenance,dict) else None
    if scope is None:
        if provenance_scope is not None:raise ValueError('来源范围与当前材料不一致')
        return
    if not isinstance(scope,dict) or set(scope)!=FIELDS or scope['kind']!='pdf-page-range':
        raise ValueError('审查范围字段或版本无效')
    start,end,total=(scope[k] for k in ('start_page','end_page','total_pages'))
    if any(type(x) is not int for x in (start,end,total)) or not 1<=start<=end<=total<=100:
        raise ValueError('审查页码范围无效')
    expected=list(range(start,end+1));omitted=[x for x in range(1,total+1) if x not in expected]
    if (scope['reviewed_pages']!=expected or scope['omitted_pages']!=omitted
            or any(type(x) is not int for x in scope['reviewed_pages']+scope['omitted_pages'])):
        raise ValueError('已审页和未覆盖页必须完整且互斥')
    if not isinstance(scope['source_document_hash'],str) or not re.fullmatch('[0-9a-f]{64}',scope['source_document_hash']):
        raise ValueError('范围选择的来源材料哈希无效')
    paragraphs=doc.get('manuscript',{}).get('paragraphs',[])
    seen=set()
    for paragraph in paragraphs:
        page=paragraph.get('page') if isinstance(paragraph,dict) else None
        locator=paragraph.get('locator',{}) if isinstance(paragraph,dict) else {}
        if (type(page) is not int or page not in expected or not isinstance(locator,dict)
                or type(locator.get('page')) is not int or locator.get('page')!=page):
            raise ValueError('段落物理页码与审查范围不一致')
        seen.add(page)
    if seen!=set(expected):raise ValueError('所选页缺少可核对的文字段落')
    if require_provenance and not isinstance(provenance,dict):
        raise ValueError('按页选择的材料必须保留来源记录')
    if provenance is not None:
        if (provenance_scope!=scope or type(provenance.get('page_count')) is not int or provenance.get('page_count')!=total
                or scope['source_document_hash']!=provenance.get('sha256')
                or provenance.get('media_type')!='application/pdf' or provenance.get('page_semantics')!='physical'):
            raise ValueError('审查范围与PDF来源记录不一致')
