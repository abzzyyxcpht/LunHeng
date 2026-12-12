"""Local SQLite snapshots; data never leaves the machine through this store."""
import json
import hashlib
import re
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote, urlsplit
from prototype.engine import verify_review, digest


def valid_session_id(sid):
    return isinstance(sid, str) and re.fullmatch(r'[0-9a-f]{32}', sid) is not None


def session_title(value):
    title = value.strip() if isinstance(value, str) else ''
    return title or '未命名稿件'


def _validate_reference_checks(document, checks):
    """Reject contradictions in retained query identity, not missing legacy fields.

    Crossref metadata is the response, so its DOI may legitimately differ from
    the query. These checks establish internal consistency, not authenticity.
    Old records without query/comparison fields cannot prove complete binding.
    """
    from prototype.references import normalize_doi, _compare

    def invalid():
        raise ValueError('引文核验记录结构无效或与当前引用、查询身份不一致')

    def doi_identity(value):
        if not isinstance(value, str):
            invalid()
        try:
            return ('doi', normalize_doi(value))
        except ValueError:
            # An invalid supplied DOI is still a valid archived failed check.
            return ('invalid', value.strip())

    for check in checks:
        if not isinstance(check, dict):
            invalid()
        candidates = document.get('references', [])
        ids = [check[key] for key in ('reference_id', 'id') if key in check]
        if ids:
            if any(not isinstance(value, str) or not value.strip() or value != ids[0] for value in ids):
                invalid()
            candidates = [ref for ref in candidates if ref['id'] == ids[0]]
            if not candidates:
                invalid()
        query_dois = [doi_identity(check[key]) for key in ('supplied_doi', 'doi') if key in check]
        source = check.get('source_url')
        if source is not None:
            if not isinstance(source, str):
                invalid()
            try:
                url = urlsplit(source)
            except ValueError:
                invalid()
            if (url.scheme != 'https' or url.netloc.lower() != 'api.crossref.org'
                    or not url.path.startswith('/works/') or url.query or url.fragment):
                invalid()
            query_dois.append(doi_identity(unquote(url.path[len('/works/'):])))
        if query_dois:
            candidates = [ref for ref in candidates
                          if all(doi_identity(ref.get('doi', '')) == value for value in query_dois)]
            if not candidates:
                invalid()
        if 'paragraph_id' in check and (ids or query_dois):
            candidates = [ref for ref in candidates if ref.get('paragraph_id') == check['paragraph_id']]
            if not candidates:
                invalid()
        # Recheck only comparisons actually retained by references.py. A changed
        # title must not inherit an old match; an unchanged provider mismatch is
        # legitimate and must remain importable. No new hashes are required.
        metadata = check.get('metadata')
        compared = check.get('compared_fields')
        mismatched = check.get('mismatched_fields')
        if (isinstance(metadata, dict) and isinstance(compared, list)
                and isinstance(mismatched, list) and (ids or query_dois)):
            def matches(ref):
                for field in compared:
                    if not isinstance(field, str):
                        invalid()
                    if field not in ('doi', 'title', 'year', 'authors') or field not in metadata:
                        continue
                    supplied, actual = ref.get(field), metadata[field]
                    if field == 'doi':
                        # Preserve references.py's comparison semantics for the
                        # response; strict query identity was checked above.
                        different = _compare(doi_identity(ref.get('doi', ''))[1]) != _compare(actual)
                    else:
                        if field == 'year':
                            supplied, actual = str(supplied), str(actual)
                        elif field == 'authors':
                            supplied = ' '.join(str(v) for v in supplied) if isinstance(supplied, list) else supplied
                            actual = ' '.join(str(v) for v in actual) if isinstance(actual, list) else actual
                        different = _compare(supplied) != _compare(actual)
                    if different != (field in mismatched):
                        return False
                return True
            if not any(matches(ref) for ref in candidates):
                invalid()


def _validate_semantic_display(semantic):
    """Check renderer inputs even for legacy snapshots without replay metadata."""
    def invalid():
        raise ValueError('模型结果展示字段结构无效，不能保存会话')

    def optional_text(record, fields):
        for field in fields:
            if record.get(field) is not None and not isinstance(record[field], str):
                invalid()

    optional_text(semantic, ('status',))
    for group in ('findings', 'generated_findings', 'withheld_findings', 'rejected_findings'):
        if group not in semantic:
            continue
        items = semantic[group]
        if not isinstance(items, list) or any(not isinstance(item, dict) for item in items):
            invalid()
        for item in items:
            if group != 'rejected_findings':
                if any(not isinstance(item.get(field), str) or not item[field].strip()
                       for field in ('id', 'paragraph_id', 'quote')):
                    invalid()
            optional_text(item, ('title', 'reason', 'suggested_action', 'basis', 'assessment',
                                 'assessment_reason', 'code'))
            if 'fact_ids' in item and (not isinstance(item['fact_ids'], list)
                                      or any(not isinstance(fid, str) for fid in item['fact_ids'])):
                invalid()
            if 'evidence' in item and (not isinstance(item['evidence'], list)
                                      or any(not isinstance(source, dict) for source in item['evidence'])):
                invalid()
            for source in item.get('evidence', []):
                if any(not isinstance(source.get(field), str) or not source[field].strip()
                       for field in ('paragraph_id', 'quote')):
                    invalid()


class SessionStore:
    def __init__(self, path):
        self.path = Path(path).resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.execute('CREATE TABLE IF NOT EXISTS sessions (id TEXT PRIMARY KEY, title TEXT NOT NULL, version INTEGER NOT NULL, saved_at TEXT NOT NULL, payload TEXT NOT NULL)')

    @contextmanager
    def _connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        try:
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def validate_payload(payload):
        if not isinstance(payload, dict):
            raise ValueError('会话必须为对象')
        base = SessionStore._validate_base_payload({key: value for key, value in payload.items() if key not in ('revision','counterevidence','expert_panel','claim_extractions')})
        if payload.get('counterevidence') is not None:
            from prototype.counterevidence import validate_counterevidence
            base['counterevidence'] = validate_counterevidence(payload['counterevidence'], base)
        if payload.get('revision') is not None:
            from prototype.revision import validate_revision
            base['revision'] = validate_revision(payload['revision'], base)
        if payload.get('expert_panel') is not None:
            # The panel envelope is replayed against the current snapshot, so a
            # panel that was edited or produced from other material is refused.
            from prototype.expert_panel import replay, _projection
            panel = payload['expert_panel']
            if not isinstance(panel, dict):
                raise ValueError('评审团记录结构无效，不能保存到同一会话')
            try:
                rebuilt = replay(panel, base['review']['input_snapshot'])
                # Replay verifies the raw outputs against the stored hash. Also
                # bind the supplied statuses and role details to that projection:
                # these are the values that saved sessions and reports display.
                if digest(_projection(panel)) != rebuilt['panel_hash']:
                    raise ValueError('评审团展示状态与回放结果不一致')
            except (ValueError, KeyError, TypeError, RecursionError):
                raise ValueError('评审团记录与当前材料不一致，不能保存到同一会话') from None
            base['expert_panel'] = panel
        if 'claim_extractions' in payload:
            items = payload['claim_extractions']
            document = base['review']['input_snapshot']
            if not isinstance(items, list) or len(items) > len(document['manuscript'].get('paragraphs', [])):
                raise ValueError('数值主张摘录必须为数组，每个稿件段落最多保留一份')
            if items:
                from prototype.claim_extraction import validate_claim_extractions
                base['claim_extractions'] = validate_claim_extractions(document, items)
        encoded = json.dumps(base, ensure_ascii=False, allow_nan=False)
        if len(encoded.encode('utf-8')) > 4 * 1024 * 1024:
            raise ValueError('包含基线的单个会话不能超过4 MiB')
        return json.loads(encoded)

    @staticmethod
    def _validate_base_payload(payload):
        """Validate one non-recursive snapshot; also used by revision replay."""
        if not isinstance(payload, dict) or set(payload) - {'review', 'history', 'semantic', 'reference_checks', 'triage', 'provenance'}:
            raise ValueError('会话只接受review、history、semantic、reference_checks、triage和provenance字段')
        review = payload.get('review')
        if not isinstance(review, dict) or not verify_review(review):
            raise ValueError('审查记录校验失败，不能保存会话')
        history = payload.get('history', [review])
        if not isinstance(history, list) or not 1 <= len(history) <= 50:
            raise ValueError('历史必须为包含1至50个版本的非空数组')
        previous = None
        seen_events = set()
        for historical_review in history:
            if not isinstance(historical_review, dict) or not verify_review(historical_review):
                raise ValueError('历史审查记录校验失败，不能保存会话')
            current_events = historical_review['events']
            if previous is not None:
                new_chain = (historical_review['version'] == 1 and len(current_events) == 1
                             and current_events[0]['previous_hash'] == '0' * 64)
                if new_chain:
                    if current_events[0]['hash'] in seen_events:
                        raise ValueError('历史版本未递增；新链起始事件不能重复使用')
                else:
                    if historical_review['version'] <= previous['version']:
                        raise ValueError('同一历史事件链中的版本必须按版本号严格递增')
                    prior_events = previous['events']
                    if (len(current_events) <= len(prior_events)
                            or current_events[:len(prior_events)] != prior_events):
                        raise ValueError('历史事件链不连续，前一版本事件必须是后一版本的前缀')
            seen_events.update(event['hash'] for event in current_events)
            previous = historical_review
        if digest(history[-1]) != digest(review):
            raise ValueError('历史末版与当前审查记录哈希不一致')
        semantic = payload.get('semantic')
        if semantic is not None and (not isinstance(semantic, dict) or semantic.get('input_hash') != review['input_hash']):
            raise ValueError('模型意见与审查材料版本不同，不能保存到同一会话')
        refs = payload.get('reference_checks')
        if isinstance(refs, dict):
            refs = refs.get('checks')
            if not isinstance(refs, list):
                raise ValueError('引文核验结果必须为checks数组')
        refs = [] if refs is None else refs
        if not isinstance(refs, list):
            raise ValueError('引文核验结果必须为checks数组')
        _validate_reference_checks(review['input_snapshot'], refs)
        if semantic is not None:
            _validate_semantic_display(semantic)
            if semantic.get('reference_checks_hash') != digest(refs):
                raise ValueError('模型意见与当前引文核验版本不同，不能合并保存')
            paragraphs = {p['id']: p['text'] for p in review['input_snapshot']['manuscript'].get('paragraphs', [])}
            for group in ('findings', 'withheld_findings'):
                candidates = semantic.get(group, [])
                if not isinstance(candidates, list):
                    raise ValueError('模型候选意见结构无效')
                for finding in candidates:
                    if not isinstance(finding, dict):
                        raise ValueError('模型候选意见结构无效')
                    text = paragraphs.get(finding.get('paragraph_id'))
                    quote = finding.get('quote')
                    anchor = finding.get('source_anchor')
                    if (not text or not isinstance(quote, str) or len(quote) < 8 or quote not in text
                            or not isinstance(anchor, dict)
                            or anchor.get('kind') != 'paragraph'
                            or anchor.get('ref') != finding['paragraph_id']
                            or anchor.get('paragraph_id') != finding['paragraph_id']
                            or anchor.get('content_hash') != hashlib.sha256(text.encode('utf-8')).hexdigest()
                            or anchor.get('quote_hash') != hashlib.sha256(quote.encode('utf-8')).hexdigest()):
                        raise ValueError('模型候选的原文定位或内容哈希不匹配')
                    for evidence in finding.get('evidence') or []:
                        if not isinstance(evidence, dict):
                            raise ValueError('模型候选的原文定位或内容哈希不匹配')
                        evidence_text = paragraphs.get(evidence.get('paragraph_id'))
                        evidence_quote = evidence.get('quote')
                        if (not evidence_text or not isinstance(evidence_quote, str)
                                or len(evidence_quote) < 8 or evidence_quote not in evidence_text):
                            raise ValueError('模型候选的原文定位或内容哈希不匹配')
        from prototype.triage import validate_triage
        triage=payload.get('triage',[])
        validate_triage(review['input_snapshot'],semantic,refs,triage)
        from prototype.provenance import validate_provenance
        validate_provenance(review['input_snapshot'],payload.get('provenance'))
        payload = {**payload, 'history': history, 'reference_checks': refs, 'triage':triage}
        encoded = json.dumps(payload, ensure_ascii=False, allow_nan=False)
        if len(encoded.encode('utf-8')) > 4 * 1024 * 1024:
            raise ValueError('单个会话不能超过4 MiB')
        return json.loads(encoded)

    def save(self, payload):
        payload=self.validate_payload(payload)
        review=payload['review']
        encoded=json.dumps(payload,ensure_ascii=False,allow_nan=False)
        title = session_title(review['input_snapshot']['manuscript'].get('title'))
        sid = uuid.uuid4().hex
        saved_at = datetime.now(timezone.utc).isoformat()
        with self._connect() as db:
            # Reserve the write transaction before counting. A concurrent save
            # or delete must see either the complete previous state or this one.
            db.execute('BEGIN IMMEDIATE')
            if db.execute('SELECT COUNT(*) FROM sessions').fetchone()[0] >= 1000:
                raise ValueError('本地会话已达1000条，请先导出需要保留的记录，再删除一条会话。')
            db.execute('INSERT INTO sessions VALUES (?,?,?,?,?)', (sid, title[:240], review['version'], saved_at, encoded))
        return sid

    def list(self):
        with self._connect() as db:
            rows = db.execute('SELECT id,title,version,saved_at FROM sessions ORDER BY saved_at DESC, rowid DESC LIMIT 1000').fetchall()
        return [{'id': sid, 'title': session_title(title), 'version': version, 'saved_at': saved_at}
                for sid, title, version, saved_at in rows]

    def archive_page(self, before=None):
        """Eight searchable snapshots plus one look-ahead, without loading payloads."""
        with self._connect() as db:
            return db.execute('SELECT rowid,id,title,version FROM sessions '
                              'WHERE rowid < ? ORDER BY rowid DESC LIMIT 9',
                              (before if before is not None else 2**63 - 1,)).fetchall()

    def recent(self, limit=100):
        """Raw rows for the archive index; callers must tolerate invalid payloads."""
        limit = max(1, min(int(limit), 500))
        with self._connect() as db:
            rows = db.execute('SELECT id,title,version,saved_at,payload FROM sessions '
                              'ORDER BY saved_at DESC, rowid DESC LIMIT ?', (limit,)).fetchall()
        return [{'id': sid, 'title': session_title(title), 'version': version,
                 'saved_at': saved_at, 'payload': payload}
                for sid, title, version, saved_at, payload in rows]

    def get(self, sid):
        if not valid_session_id(sid):
            raise ValueError('会话ID格式不正确')
        with self._connect() as db:
            row = db.execute('SELECT CASE WHEN length(CAST(payload AS BLOB)) <= 4194304 THEN payload END '
                             'FROM sessions WHERE id=?', (sid,)).fetchone()
        if row is not None and row[0] is None:
            raise ValueError('单个会话不能超过4 MiB')
        return self.validate_payload(json.loads(row[0])) if row else None

    def delete(self, sid):
        if not valid_session_id(sid):
            raise ValueError('会话ID格式不正确')
        with self._connect() as db:
            return db.execute('DELETE FROM sessions WHERE id=?', (sid,)).rowcount == 1
