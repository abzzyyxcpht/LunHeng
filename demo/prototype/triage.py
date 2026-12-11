"""Author decisions bound to a particular candidate and material snapshot.

Hashes detect internal inconsistencies, not deliberate re-signing by a local
editor. Author acceptance is a workflow state, never a scientific truth label.
"""
from __future__ import annotations
import copy
import hashlib
from datetime import datetime, timezone
from prototype.engine import digest
from prototype.computed_facts import computed_facts_digest, validate_computed_facts, validate_fact_ids

ACTIONS={'accept','defer','reject'}
MAX_EVENTS=200
EVENT_FIELDS={'sequence','candidate_id','candidate_hash','input_hash','semantic_hash',
              'action','note','created_at','previous_hash','hash'}


def _validate_v3_projection(doc, semantic, refs):
    """Check internal provenance, not authenticity against a malicious re-signer.

    Final candidates are a deterministic projection of generated candidates and
    the recorded necessity decisions. Validate that projection before the first
    author event as well as when checking an existing event chain.
    """
    def invalid():
        raise ValueError('模型候选、必要性复核与最终意见不一致，不能保存或裁决')

    generated = semantic.get('generated_findings')
    quality = semantic.get('quality')
    if (not isinstance(generated, list) or not isinstance(quality, dict)
            or not isinstance(semantic.get('withheld_findings'), list)):
        invalid()
    snapshot = {'document': doc, 'reference_checks': refs}
    is_v4 = semantic.get('schema_version') == 'lunheng.semantic.v4'
    if is_v4:
        facts = validate_computed_facts(doc, semantic.get('computed_facts'))
        if (semantic.get('facts_hash') != facts['facts_hash']
                or quality.get('facts_hash') != facts['facts_hash']):
            invalid()
        snapshot['computed_facts'] = computed_facts_digest(facts)
    if (semantic.get('review_input_hash') != digest(snapshot)
            or quality.get('input_hash') != semantic['input_hash']
            or quality.get('reference_checks_hash') != semantic['reference_checks_hash']
            or quality.get('candidates_hash') != digest(generated)):
        invalid()
    for item in generated:
        if (item.get('basis') not in ('direct_conflict', 'material_gap', 'optional_suggestion')
                or item.get('source_candidate_hash') != digest({key: value for key, value in item.items()
                                                              if key != 'source_candidate_hash'})):
            invalid()
        if is_v4:
            validate_fact_ids(item.get('fact_ids'), facts)
            if item.get('facts_hash') != facts['facts_hash']:
                invalid()
    if is_v4:
        from prototype.semantic_review import validate_generated_candidates
        validate_generated_candidates(semantic, doc, refs)
    expected_quality_input = digest({'snapshot': snapshot, 'candidates': generated})
    if ('review_input_hash' in quality and quality['review_input_hash'] != expected_quality_input):
        invalid()
    if type(quality.get('attempted')) is not bool:
        invalid()
    if quality['attempted'] and quality.get('review_input_hash') != expected_quality_input:
        invalid()

    status = quality.get('status')
    expected, withheld = [], []
    if status == 'completed':
        if not generated or not quality['attempted'] or semantic.get('status') != 'completed':
            invalid()
        # Reuse the output gate: no missing, duplicate, unknown, or extended decisions.
        from prototype.quality_review import _parse_decisions
        decisions = _parse_decisions(quality.get('model_output_text'), {item['id'] for item in generated})
        if decisions != quality.get('decisions'):
            invalid()
        by_id = {item['candidate_id']: item for item in decisions}
        for original in generated:
            decision = by_id[original['id']]
            projected = {**original, 'original_basis': original['basis'],
                         'assessment': decision['verdict'], 'assessment_reason': decision['reason']}
            if decision['verdict'] == 'downgrade':
                projected['basis'] = 'optional_suggestion'
            (withheld if decision['verdict'] == 'abstain' else expected).append(projected)
    elif status == 'failed':
        error = quality.get('error')
        if (semantic.get('status') != 'partial' or quality.get('decisions') != []
                or not isinstance(error, dict) or not isinstance(error.get('message'), str)
                or not error['message'].strip()):
            invalid()
        expected = [{**original, 'original_basis': original['basis'], 'assessment': 'unassessed',
                     'assessment_reason': error['message']} for original in generated]
    elif status == 'skipped':
        if (generated or quality['attempted'] or quality.get('decisions') != []
                or quality.get('reason') != 'no_candidates' or semantic.get('status') != 'completed'):
            invalid()
    else:
        invalid()
    # Exact equality also disallows new candidates, cross-group duplicate IDs,
    # evidence/role edits, and upgrading a kept optional suggestion to a defect.
    if semantic['findings'] != expected or semantic['withheld_findings'] != withheld:
        invalid()


def _anchor(paragraphs,pid,quote):
    text=paragraphs.get(pid)
    if (not text or not isinstance(quote,str) or len(quote)<8 or quote not in text):
        raise ValueError('模型候选的原文定位或内容哈希不匹配')
    return {'kind':'paragraph','ref':pid,'paragraph_id':pid,
            'content_hash':hashlib.sha256(text.encode('utf-8')).hexdigest(),
            'quote_hash':hashlib.sha256(quote.encode('utf-8')).hexdigest()}

def validate_semantic_binding(doc,semantic,reference_checks=None):
    refs=[] if reference_checks is None else reference_checks
    if not isinstance(refs,list):raise ValueError('引文核验结果必须为checks数组')
    if semantic is None:return
    if not isinstance(semantic,dict) or semantic.get('input_hash')!=digest(doc):
        raise ValueError('模型意见与审查材料版本不同，不能保存到同一会话')
    if semantic.get('reference_checks_hash')!=digest(refs):
        raise ValueError('模型意见与当前引文核验版本不同，不能合并保存')
    # Nonfinite values or opaque Python values must not enter an audit digest.
    try:digest(semantic)
    except (ValueError,TypeError,RecursionError):raise ValueError('模型结果必须为有限JSON数据') from None
    has_v4_fields = ('computed_facts' in semantic or 'facts_hash' in semantic
                     or any(isinstance(item, dict) and ('fact_ids' in item or 'facts_hash' in item)
                            for group in ('findings', 'generated_findings', 'withheld_findings')
                            for item in (semantic.get(group) if isinstance(semantic.get(group), list) else [])))
    if has_v4_fields and semantic.get('schema_version') != 'lunheng.semantic.v4':
        raise ValueError('V4计算事实结果不能降级为旧版归档结构')
    paragraphs={p['id']:p['text'] for p in doc['manuscript']['paragraphs']}
    for group in ('findings','generated_findings','withheld_findings'):
        if group!='findings' and group not in semantic:continue
        findings=semantic.get(group)
        if not isinstance(findings,list) or len(findings)>8:
            raise ValueError('模型候选意见结构无效')
        seen=set()
        for finding in findings:
            if not isinstance(finding,dict):raise ValueError('模型候选意见结构无效')
            fid=finding.get('id')
            if not isinstance(fid,str) or not fid.strip() or len(fid)>160 or fid in seen:
                raise ValueError('模型候选ID无效或重复')
            seen.add(fid)
            primary=_anchor(paragraphs,finding.get('paragraph_id'),finding.get('quote'))
            if finding.get('source_anchor')!=primary:
                raise ValueError('模型候选的原文定位或内容哈希不匹配')
            evidence=finding.get('evidence')
            if evidence is None:
                if 'anchors' in finding and finding['anchors']!=[primary]:
                    raise ValueError('模型候选的原文定位或内容哈希不匹配')
                continue
            if not isinstance(evidence,list) or not 1<=len(evidence)<=4:
                raise ValueError('多段证据必须包含1至4个引用')
            anchors=[]
            for item in evidence:
                if not isinstance(item,dict) or item.get('role') not in ('claim','context','counterevidence'):
                    raise ValueError('证据角色或结构无效')
                anchor=_anchor(paragraphs,item.get('paragraph_id'),item.get('quote'))
                if item.get('source_anchor')!=anchor:
                    raise ValueError('多段证据的原文定位或内容哈希不匹配')
                anchors.append(anchor)
            primary_covered = any(item['paragraph_id'] == finding['paragraph_id']
                                  and (finding['quote'] in item['quote'] or item['quote'] in finding['quote'])
                                  for item in evidence)
            if not primary_covered or finding.get('anchors')!=anchors:
                raise ValueError('主引文和多段证据定位不一致')
    # Legacy V2 fixtures have neither a V3 marker nor a source-candidate hash.
    # Keeping the hash check prevents removal of just the marker bypassing V3.
    if (semantic.get('schema_version') in ('lunheng.semantic.v3', 'lunheng.semantic.v4')
            or any('source_candidate_hash' in item
                   for group in ('findings', 'generated_findings', 'withheld_findings')
                   for item in semantic.get(group, []))):
        _validate_v3_projection(doc, semantic, refs)

def validate_triage(doc,semantic,reference_checks,events):
    validate_semantic_binding(doc,semantic,reference_checks)
    if not isinstance(events,list) or len(events)>MAX_EVENTS:
        raise ValueError('裁决历史必须为不超过200项的数组')
    if not events:return
    if semantic is None:raise ValueError('没有模型候选，不能保存裁决历史')
    candidates={f['id']:f for f in semantic['findings']}
    input_hash,semantic_hash=digest(doc),digest(semantic)
    previous='0'*64
    previous_time=None
    for sequence,event in enumerate(events,1):
        if not isinstance(event,dict) or set(event)!=EVENT_FIELDS:
            raise ValueError('裁决事件字段不完整或含有未允许字段')
        candidate=candidates.get(event.get('candidate_id'))
        if candidate is None:raise ValueError('裁决指向不存在或已弃权的候选')
        if type(event['sequence']) is not int or event['sequence']!=sequence:
            raise ValueError('裁决事件序号不连续')
        if (event['input_hash']!=input_hash or event['semantic_hash']!=semantic_hash
                or event['candidate_hash']!=digest(candidate)):
            raise ValueError('裁决与材料或候选版本不同，请保存旧会话后重新处理')
        if (not isinstance(event['action'],str) or event['action'] not in ACTIONS or not isinstance(event['note'],str)
                or not 1<=len(event['note'])<=1000 or event['note']!=event['note'].strip()):
            raise ValueError('裁决须选择采纳、暂缓或拒绝，并填写1至1000字理由')
        try:
            timestamp=datetime.fromisoformat(event['created_at'])
            if timestamp.tzinfo is None or (previous_time is not None and timestamp<previous_time):
                raise ValueError()
        except (ValueError,TypeError):raise ValueError('裁决时间无效或顺序错误') from None
        if event['previous_hash']!=previous or event['hash']!=digest({k:v for k,v in event.items() if k!='hash'}):
            raise ValueError('裁决事件链校验失败')
        previous=event['hash']
        previous_time=timestamp

def append_decision(doc,semantic,reference_checks,events,candidate_id,action,note):
    validate_triage(doc,semantic,reference_checks,events)
    if semantic is None:raise ValueError('请先取得模型候选意见')
    if len(events)>=MAX_EVENTS:raise ValueError('当前材料已达到200项裁决记录上限')
    if not isinstance(action,str) or action not in ACTIONS or not isinstance(note,str) or not 1<=len(note.strip())<=1000:
        raise ValueError('裁决须选择采纳、暂缓或拒绝，并填写1至1000字理由')
    if not isinstance(candidate_id,str):raise ValueError('候选ID无效')
    candidate=next((f for f in semantic['findings'] if f['id']==candidate_id),None)
    if candidate is None:raise ValueError('裁决指向不存在或已弃权的候选')
    event={'sequence':len(events)+1,'candidate_id':candidate_id,'candidate_hash':digest(candidate),
           'input_hash':digest(doc),'semantic_hash':digest(semantic),'action':action,'note':note.strip(),
           'created_at':datetime.now(timezone.utc).isoformat(),
           'previous_hash':events[-1]['hash'] if events else '0'*64}
    event['hash']=digest(event)
    result=copy.deepcopy(events)+[event]
    validate_triage(doc,semantic,reference_checks,result)
    return result
