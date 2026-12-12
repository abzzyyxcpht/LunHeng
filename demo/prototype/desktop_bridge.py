"""One UTF-8 JSON request per process for the native desktop workbench."""

import copy
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile

from .audit_io import export_saved_audit, import_audit
from .closure_evidence import build_closure_evidence, matches_source_span
from .engine import rebuttal, review, validate_input
from .ingest import MAX_FILE_BYTES, ingest_document, parse_experiment_csv
from .jiuwen_swarm import WorkSwarmRunner
from .report_export import _location, build_author_report
from .session_store import SessionStore, session_title


def read_file(name, limit=MAX_FILE_BYTES):
    if not isinstance(name, str) or not name.strip():
        raise ValueError('请选择本地文件。')
    with Path(name).open('rb') as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError(f'文件超过 {limit // 1024 // 1024} MiB：{Path(name).name}')
    return data


def material(request, previous=None):
    """Preserve experiment rows only on revision, matching the workbench import flow."""
    path = request.get('path')
    csv = request.get('csv')
    previous_doc = previous['review']['input_snapshot'] if previous else None
    if path:
        name, content = Path(path).name, read_file(path)
        if Path(name).suffix.lower() == '.json':
            doc = json.loads(content.decode('utf-8-sig'))
            if not isinstance(doc, dict) or not isinstance(doc.get('manuscript'), dict):
                raise ValueError('结构化稿件须包含 manuscript 对象。审计 JSON 请用「导入审计记录」。')
            doc.setdefault('experiment', {})
            validate_input(doc)
            provenance = {
                'filename': name,
                'sha256': hashlib.sha256(content).hexdigest(),
                'media_type': 'application/json',
                'extraction_method': 'structured-json',
            }
            warnings = []
        else:
            taken = ingest_document(name, content)
            doc, provenance, warnings = taken['document'], taken['provenance'], taken['warnings']
        if previous_doc and not csv and Path(name).suffix.lower() != '.json':
            prior = previous_doc['experiment']
            if prior.get('train_ids') or prior.get('test_rows'):
                doc['experiment'].update({key: prior.get(key, []) for key in ('train_ids', 'test_rows')})
                warnings.append('本次修订沿用前版的实验记录。')
    elif previous:
        doc = copy.deepcopy(previous_doc)
        provenance, warnings = previous.get('provenance'), []
    else:
        raise ValueError('请先选择稿件。')
    if csv:
        result = parse_experiment_csv(read_file(csv).decode('utf-8-sig'))
        doc['experiment'].update(result['experiment'])
        warnings.extend(result['warnings'])
    if doc['experiment'].get('test_rows') or doc['experiment'].get('train_ids'):
        warnings = [w for w in warnings if not w.startswith('未导入实验数据')]
    return doc, provenance, warnings


def source_anchors(finding, document, paragraphs):
    result = []
    for anchor in finding.get('anchors', []):
        ref = anchor.get('ref')
        pid = anchor.get('paragraph_id') or (ref if anchor.get('kind') == 'paragraph' else None)
        paragraph = paragraphs.get(pid, {})
        if anchor.get('kind') == 'span' and (not paragraph or not matches_source_span(anchor, paragraph)):
            result.append(
                {
                    'label': '历史位置 · ' + anchor.get('label', ''),
                    'quote': anchor.get('quote', ''),
                    'context': '本版原文无法核对这处历史引文。',
                }
            )
            continue
        label = _location(anchor, paragraphs)
        if anchor.get('label') and anchor['label'] != label:
            label += ' · ' + anchor['label']
        quote = anchor.get('quote', '')
        context = anchor.get('context_quote') or paragraph.get('text', '')
        if anchor.get('kind') == 'reference' and not context:
            match = next((r for r in document.get('references', []) if r.get('id') == ref), {})
            context = ' · '.join(str(match[k]) for k in ('title', 'doi', 'claim') if match.get(k))
        if not context and ref and ref.startswith('experiment.'):
            value = document['experiment'].get(ref.partition('.')[2])
            if value is not None:
                context = json.dumps(value[:8] if isinstance(value, list) else value, ensure_ascii=False)
                if isinstance(value, list) and len(value) > 8:
                    context += f'（显示前 8 条，共 {len(value)} 条）'
        result.append({'label': label, 'quote': quote, 'context': context,
                       **({'paragraph_id': pid} if paragraph else {})})
    return result


def describe(sid, payload, warnings=()):
    current = payload['review']
    history = payload['history']
    document = current['input_snapshot']
    paragraphs = {p['id']: p for p in document['manuscript'].get('paragraphs', [])}
    chain = {event['hash'] for event in current['events']}
    closed = {}
    for index, historical in enumerate(history):
        if historical['integrity']['chain_head'] in chain and (historical.get('rebuttal') or {}).get(
            'closed_ids'
        ):
            comparison = build_closure_evidence(historical, history[: index + 1])
            closed.update({item['id']: item['evidence'] for item in comparison['items']})
    findings = []
    for item in current['findings']:
        if item['status'] == 'resolved':
            anchors = []
            for row in closed.get(item['id'], []):
                for key, side in (('before', '原稿'), ('after', '修订稿')):
                    point = row.get(key)
                    if point:
                        anchors.append(
                            {
                                'label': side + ' · ' + point['location'],
                                'quote': point['text'],
                                'context': row['label'],
                            }
                        )
        else:
            anchors = source_anchors(item, document, paragraphs)
        findings.append(
            {
                **{k: item.get(k, '') for k in ('id', 'title', 'status', 'severity', 'action')},
                'detail': item.get('resolution') or item.get('detail', ''),
                'anchors': anchors,
                'evidence': item.get('evidence', []),
            }
        )
    return {
        'id': sid,
        'title': session_title(document['manuscript'].get('title')),
        'summary': current['summary'],
        'versions': len(history),
        'findings': findings,
        'filename': (payload.get('provenance') or {}).get('filename', ''),
        'warnings': list(warnings),
    }


def export_file(store, request, session):
    fmt = request.get('format')
    if fmt == 'json':
        data = json.dumps(export_saved_audit(store, request['id']), ensure_ascii=False, indent=2) + '\n'
    elif fmt in ('html', 'markdown'):
        data = build_author_report(session)[fmt]
    else:
        raise ValueError('导出格式须为 json、html 或 markdown。')
    path = Path(request['path']).resolve()
    if (
        path.suffix.lower()
        not in {'json': {'.json'}, 'html': {'.html', '.htm'}, 'markdown': {'.md', '.markdown'}}[fmt]
    ):
        raise ValueError('请使用与报告格式匹配的文件扩展名。')
    # Publish only a complete report. Renaming on Windows refuses an existing
    # destination, including one that appeared after the Save dialog closed.
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
        staging = Path(temporary.name)
    try:
        staging.write_bytes(data.encode('utf-8'))
        if request.get('overwrite') is True:
            os.replace(staging, path)
        elif os.name == 'nt':
            os.rename(staging, path)
        else:
            os.link(staging, path)
    except FileExistsError:
        raise ValueError('目标文件已存在，请选择新文件名或确认覆盖。') from None
    finally:
        staging.unlink(missing_ok=True)
    return {'path': str(path)}


def load_session(store, sid):
    value = store.get(sid)
    if value is None:
        raise ValueError('复审记录不存在。')
    return value


def workflow(op, request, store):
    python = Path(sys.executable)
    portable_python = python if (python.parent / 'portable-runtime.json').is_file() else None
    runner = WorkSwarmRunner(store.path.parent / 'workswarm', portable_python)
    warnings = []
    if op == 'workflow_list':
        return {'runs': runner.list()}
    if op == 'workflow_start':
        payload = load_session(store, request.get('id'))
        state = runner.start(payload['review']['input_snapshot'], payload.get('provenance'))
    elif op == 'workflow_get':
        state = runner.get(request['run_id'])
    elif op == 'workflow_resume':
        doc, provenance = None, None
        if request.get('path') or request.get('csv'):
            prior = runner.get(request['run_id'])
            doc, provenance, warnings = material(request, prior)
        state = runner.resume(
            request['run_id'], request['correlation_id'], request['response'], doc, provenance
        )
    else:
        raise ValueError('无法识别的作者任务操作。')
    current = state.get('review') or {}
    return {
        'run_id': state['run_id'],
        'status': state['status'],
        'title': session_title(current.get('input_snapshot', {}).get('manuscript', {}).get('title')),
        'correlation_id': (state.get('pending') or {}).get('correlation_id', ''),
        'events': state['events'],
        'summary': current.get('summary', {}),
        'updated_at': state['updated_at'],
        'warnings': warnings,
        'runtime': state.get('runtime'),
    }


def dispatch(request):
    if not isinstance(request, dict) or not isinstance(request.get('op'), str):
        raise ValueError('桌面请求缺少操作名。')
    from .desktop_settings_store import data_folder

    store = SessionStore(data_folder(request.get('data_dir')) / 'sessions.sqlite3')
    op, sid = request['op'], request.get('id')
    if op.startswith('workflow_'):
        return workflow(op, request, store)
    if op == 'list':
        return {'sessions': [dict(item, updated_at=item['saved_at']) for item in store.list()]}
    if op == 'delete':
        return {'deleted': store.delete(sid)}
    if op == 'insights':
        from .insights import build_insights
        payload = load_session(store, sid)
        current = payload['review']
        return build_insights(current['input_snapshot'], current, payload.get('history'), payload.get('provenance'))
    if op == 'evidence_chain':
        from .evidence_chain import build_evidence_chain
        return build_evidence_chain(load_session(store, sid))
    if op == 'investigate':
        from .audit_experience import AuditExperienceStore
        from .jiuwen_investigator import investigate_workspace
        payload = load_session(store, sid) if sid else {}
        exp_store = AuditExperienceStore(data_folder(request.get('data_dir')) / 'experience.sqlite3')
        return investigate_workspace(
            request.get('prompt', ''),
            payload,
            finding_id=request.get('finding_id'),
            allow_model=bool(request.get('allow_model', False)),
            experience_store=exp_store,
        )
    if op == 'experience_list':
        from .audit_experience import AuditExperienceStore
        exp_store = AuditExperienceStore(data_folder(request.get('data_dir')) / 'experience.sqlite3')
        return exp_store.snapshot()
    if op == 'experience_add':
        from .audit_experience import AuditExperienceStore
        exp_store = AuditExperienceStore(data_folder(request.get('data_dir')) / 'experience.sqlite3')
        exp = exp_store.add_experience(
            request.get('category', 'false_positive_pattern'),
            request.get('title', ''),
            request.get('pattern_text', ''),
            request.get('guidance', ''),
            source_finding_id=request.get('source_finding_id'),
        )
        return {'experience': exp, **exp_store.snapshot()}
    if op == 'model_config':
        from .llm_bridge import detailed_model_status
        return detailed_model_status()
    if op == 'open':
        return describe(sid, load_session(store, sid))
    if op == 'manuscript_text':
        current = load_session(store, sid)['review']
        manuscript = current['input_snapshot']['manuscript']
        paragraphs = manuscript.get('paragraphs', [])
        index = {p['id']: p for p in paragraphs}
        return {'version': current['version'], 'title': manuscript.get('title') or '当前稿件',
                'paragraphs': [{'id': p['id'], 'text': p['text'],
                                'location': _location({'kind': 'paragraph', 'ref': p['id']}, index)}
                               for p in paragraphs]}
    if op == 'report':
        return {'markdown': build_author_report(load_session(store, sid))['markdown']}
    if op == 'export':
        return export_file(store, request, load_session(store, sid))
    warnings = []
    if op == 'import_audit':
        session = import_audit(json.loads(read_file(request['path'], 48 * 1024 * 1024).decode('utf-8-sig')))
    elif op == 'check':
        document, provenance, warnings = material(request)
        current = review(document)
        session = {'review': current, 'history': [current], 'provenance': provenance}
    elif op == 'recheck':
        previous = load_session(store, sid)
        document, provenance, warnings = material(request, previous)
        current = rebuttal(previous['review'], document, request.get('response') or '')
        session = {'review': current, 'history': previous['history'] + [current], 'provenance': provenance}
        # An unchanged input can carry its validated observations. Revision
        # comparisons relate to a specific review version, and stay in its saved snapshot.
        if (
            previous['review']['input_hash'] == current['input_hash']
            and previous.get('provenance') == provenance
        ):
            for key in ('reference_checks', 'semantic', 'triage', 'expert_panel', 'claim_extractions'):
                if key in previous:
                    session[key] = previous[key]
    else:
        raise ValueError('无法识别的桌面操作。')
    result = describe('', session, warnings)
    result['id'] = store.save(session)
    return result


def main():
    try:
        request = json.loads(sys.stdin.buffer.read().decode('utf-8-sig'))
        output = {'ok': True, 'result': dispatch(request)}
    except (ValueError, OSError, RuntimeError, KeyError, TypeError, sqlite3.Error, RecursionError) as exc:
        output = {'ok': False, 'error': str(exc)}
    sys.stdout.buffer.write(json.dumps(output, ensure_ascii=False, allow_nan=False).encode('utf-8') + b'\n')


if __name__ == '__main__':
    main()
