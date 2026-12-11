"""Validate portable audit exports without storage or model side effects."""
from prototype.session_store import SessionStore, session_title

ALLOWED={'format','project','team','scope','reviews','reference_checks','semantic','triage','provenance','revision','counterevidence','expert_panel','claim_extractions'}


def export_saved_audit(store, sid):
    """Convert one validated saved session into a portable audit without resealing a review."""
    session = store.get(sid)
    if session is None:
        return None
    attachments = {k: v for k, v in session.items() if k not in ('review', 'history')}
    return {'format': 'lunheng.audit.v5', 'reviews': session['history'], **attachments}


def audit_filename(audit, sid):
    latest = audit['reviews'][-1]
    title = session_title(latest['input_snapshot']['manuscript'].get('title'))
    name = ''.join(c if c.isprintable() and c not in '<>:"/\\|?*' else '_' for c in title[:48])
    name = name.strip(' .') or '未命名稿件'
    return f"{name}_v{latest['version']}_审计包_{sid[:8]}.json"


def import_audit(audit):
    if not isinstance(audit,dict) or set(audit)-ALLOWED:
        raise ValueError('审计包必须为支持的对象，不能含未知字段')
    if audit.get('format') not in (None,'lunheng.audit.v3','lunheng.audit.v4','lunheng.audit.v5'):
        raise ValueError('不支持的审计包版本')
    if 'revision' in audit and audit.get('format') != 'lunheng.audit.v5':
        raise ValueError('跨版本基线需要V5审计包格式')
    if 'counterevidence' in audit and audit.get('format') != 'lunheng.audit.v5':
        raise ValueError('全文反证记录需要V5审计包格式')
    if 'expert_panel' in audit and audit.get('format') != 'lunheng.audit.v5':
        raise ValueError('多角色评审团记录需要V5审计包格式')
    if 'claim_extractions' in audit and audit.get('format') != 'lunheng.audit.v5':
        raise ValueError('数值主张摘录需要 V5 审计包格式')
    for key in ('project','team','scope'):
        if key in audit and (not isinstance(audit[key],str) or len(audit[key])>10000):
            raise ValueError('审计包说明字段格式或长度无效')
    history=audit.get('reviews')
    if not isinstance(history,list) or not 1<=len(history)<=50:
        raise ValueError('审计包必须包含1至50个历史审查版本')
    payload={'review':history[-1],'history':history,
             'reference_checks':audit.get('reference_checks',[]),'triage':audit.get('triage',[])}
    # Absent and explicitly null attachments are both valid. Expanding absent
    # fields would make a previously accepted snapshot at the size limit unreadable.
    for key in ('semantic', 'provenance', 'revision', 'counterevidence', 'expert_panel', 'claim_extractions'):
        if key in audit:
            payload[key] = audit[key]
    try:return SessionStore.validate_payload(payload)
    except (KeyError,TypeError,AttributeError,RecursionError):
        raise ValueError('审计包结构不完整或不合法；未恢复任何材料') from None
