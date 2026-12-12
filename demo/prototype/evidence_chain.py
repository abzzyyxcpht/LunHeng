"""从已验证会话派生统一证据链，不修改规则、模型或作者原始记录。"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from .insights import build_insights, rule_paragraph_id

SCHEMA = 'lunheng.evidence-chain.v1'
MODEL_BOUNDARY = '模型候选，不是确定性事实；必须回到逐字证据并由作者核对。'
AUTHOR_BOUNDARY = '作者决定只记录人的判断，不自动关闭规则工单。'


def _items(value: Any) -> list[dict]:
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _text(value: Any, limit: int = 2000) -> str:
    return str(value)[:limit] if value is not None else ''


def build_evidence_chain(session: dict) -> dict:
    """返回节点、边、时间线与复核范围；输入必须是当前会话的只读快照。"""
    session = session if isinstance(session, dict) else {}
    review = session.get('review') if isinstance(session.get('review'), dict) else {}
    document = review.get('input_snapshot') if isinstance(review.get('input_snapshot'), dict) else {}
    history = _items(session.get('history'))
    provenance = session.get('provenance') if isinstance(session.get('provenance'), dict) else {}
    paragraphs = {
        item.get('id'): item for item in _items((document.get('manuscript') or {}).get('paragraphs'))
        if isinstance(item.get('id'), str)
    }
    nodes: list[dict] = []
    edges: list[dict] = []
    node_ids: set[str] = set()
    edge_ids: set[tuple[str, str, str]] = set()

    def add_node(node: dict) -> str:
        ident = node['id']
        if ident not in node_ids:
            node_ids.add(ident)
            nodes.append(node)
        return ident

    def add_edge(source: str, target: str, kind: str, origin: str) -> None:
        key = (source, target, kind)
        if source in node_ids and target in node_ids and key not in edge_ids:
            edge_ids.add(key)
            edges.append({'id': f'edge:{len(edges) + 1}', 'from': source, 'to': target,
                          'kind': kind, 'origin': origin})

    def add_location(anchor: dict, owner: str, origin: str) -> tuple[str, bool]:
        if origin == 'deterministic':
            paragraph_id = rule_paragraph_id(anchor)
        else:
            paragraph_id = anchor.get('paragraph_id') or anchor.get('ref')
        if not isinstance(paragraph_id, str) or paragraph_id not in paragraphs:
            return '', False
        paragraph = paragraphs[paragraph_id]
        quote = anchor.get('quote')
        if isinstance(quote, str) and quote.strip() and quote not in (paragraph.get('text') or ''):
            return '', False
        add_node({'id': f'paragraph:{paragraph_id}', 'kind': 'paragraph', 'origin': 'source',
                  'title': f'稿件 §{paragraph_id}', 'status': 'available',
                  'paragraph_id': paragraph_id, 'quote': _text(paragraph.get('text'), 1000)})
        add_edge(owner, f'paragraph:{paragraph_id}', 'locates', origin)
        ranges = _items(paragraph.get('source_ranges'))
        source_path = anchor.get('source_path') or paragraph.get('source_path') or (
            ranges[0].get('source_path') if ranges else '')
        if isinstance(source_path, str) and source_path:
            source_id = f'source:{source_path}'
            add_node({'id': source_id, 'kind': 'source', 'origin': 'source',
                      'title': source_path, 'status': 'available', 'source_path': source_path,
                      'line_start': anchor.get('source_line_start') or (ranges[0].get('line_start') if ranges else None),
                      'line_end': anchor.get('source_line_end') or (ranges[0].get('line_end') if ranges else None)})
            add_edge(f'paragraph:{paragraph_id}', source_id, 'derived_from', 'source')
        elif isinstance(paragraph.get('page'), int):
            filename = provenance.get('filename') or '当前 PDF'
            source_id = f'source:{filename}#page-{paragraph["page"]}'
            add_node({'id': source_id, 'kind': 'source', 'origin': 'source', 'title': str(filename),
                      'status': 'available', 'source_path': str(filename), 'page': paragraph['page']})
            add_edge(f'paragraph:{paragraph_id}', source_id, 'derived_from', 'source')
        return f'paragraph:{paragraph_id}', True

    unbound = 0
    for finding in _items(review.get('findings')):
        ident = _text(finding.get('id'), 300)
        if not ident:
            continue
        owner = add_node({'id': f'finding:{ident}', 'kind': 'finding', 'origin': 'deterministic',
                          'title': _text(finding.get('title') or ident, 500), 'status': _text(finding.get('status'), 100),
                          'severity': _text(finding.get('severity'), 50), 'role': _text(finding.get('role'), 100),
                          'detail': _text(finding.get('detail')), 'evidence_status': 'bound', 'boundary': '确定性规则结果。'})
        anchors = _items(finding.get('anchors'))
        bound = False
        for anchor in anchors:
            _, located = add_location(anchor, owner, 'deterministic')
            bound = bound or located
        if not bound:
            unbound += 1
            nodes[next(index for index, node in enumerate(nodes) if node['id'] == owner)]['evidence_status'] = 'unbound'

    semantic = session.get('semantic') if isinstance(session.get('semantic'), dict) else {}
    candidates = _items(semantic.get('findings')) + _items(semantic.get('withheld_findings'))
    for candidate in candidates:
        ident = _text(candidate.get('id'), 300)
        if not ident:
            continue
        owner = add_node({'id': f'candidate:{ident}', 'kind': 'model_candidate', 'origin': 'model',
                          'title': _text(candidate.get('title') or ident, 500),
                          'status': _text(candidate.get('status') or candidate.get('assessment') or 'candidate', 100),
                          'detail': _text(candidate.get('reason')), 'quote': _text(candidate.get('quote'), 1000),
                          'paragraph_id': _text(candidate.get('paragraph_id'), 300),
                          'evidence_status': 'bound', 'boundary': MODEL_BOUNDARY})
        evidence = _items(candidate.get('evidence')) or [candidate]
        bound = False
        for anchor in evidence:
            _, located = add_location(anchor, owner, 'model')
            bound = bound or located
        if not bound:
            unbound += 1
            nodes[next(index for index, node in enumerate(nodes) if node['id'] == owner)]['evidence_status'] = 'unbound'

    panel = session.get('expert_panel') if isinstance(session.get('expert_panel'), dict) else {}
    for finding in _items(panel.get('findings')):
        ident = _text(finding.get('id'), 300)
        if not ident:
            continue
        owner = add_node({'id': f'panel:{ident}', 'kind': 'panel_finding', 'origin': 'model',
                          'title': _text(finding.get('title') or ident, 500), 'status': _text(finding.get('status'), 100),
                          'detail': _text(finding.get('reason')), 'quote': _text(finding.get('quote'), 1000),
                          'paragraph_id': _text(finding.get('paragraph_id'), 300),
                          'evidence_status': 'bound', 'boundary': '同源模型角色的候选与分歧，不是独立专家结论。'})
        _, located = add_location(finding, owner, 'model')
        if not located:
            unbound += 1
            nodes[next(index for index, node in enumerate(nodes) if node['id'] == owner)]['evidence_status'] = 'unbound'

    counter = session.get('counterevidence') if isinstance(session.get('counterevidence'), dict) else {}
    result = counter.get('result') if isinstance(counter.get('result'), dict) else {}
    for index, decision in enumerate(_items(result.get('decisions')), 1):
        candidate_id = _text(decision.get('candidate_id'), 300)
        owner = add_node({'id': f'counter:{candidate_id or index}', 'kind': 'counterevidence', 'origin': 'model',
                          'title': f'全文反证 · {candidate_id or index}', 'status': _text(decision.get('verdict'), 100),
                          'detail': _text(decision.get('reason')), 'evidence_status': 'bound',
                          'boundary': '模型对入选片段的辅助判断；检索不足不证明全文没有答案。'})
        if f'candidate:{candidate_id}' in node_ids:
            add_edge(owner, f'candidate:{candidate_id}', 'reviews', 'model')
        bound = False
        for anchor in _items(decision.get('evidence')):
            _, located = add_location(anchor, owner, 'model')
            bound = bound or located
        if not bound:
            unbound += 1
            nodes[next(index for index, node in enumerate(nodes) if node['id'] == owner)]['evidence_status'] = 'unbound'

    timeline = []
    for event in _items(session.get('triage')):
        sequence = event.get('sequence')
        candidate_id = _text(event.get('candidate_id'), 300)
        owner = add_node({'id': f'author:{sequence}', 'kind': 'author_decision', 'origin': 'author',
                          'title': f'作者处置 · {candidate_id}', 'status': _text(event.get('action'), 100),
                          'detail': _text(event.get('note')), 'created_at': _text(event.get('created_at'), 100),
                          'boundary': AUTHOR_BOUNDARY})
        if f'candidate:{candidate_id}' in node_ids:
            add_edge(owner, f'candidate:{candidate_id}', 'decides', 'author')
        timeline.append({'kind': 'author', 'node_id': owner, 'sequence': sequence,
                         'timestamp': _text(event.get('created_at'), 100),
                         'title': f'作者处置 {candidate_id}', 'status': _text(event.get('action'), 100)})

    for item in history or [review]:
        version = item.get('version')
        chain_head = _text((item.get('integrity') or {}).get('chain_head'), 128)
        identity = f'review:{version}'
        if identity in node_ids and chain_head:
            identity += ':' + chain_head
        events = _items(item.get('events'))
        timestamp = _text(events[-1].get('timestamp'), 100) if events else ''
        node_id = add_node({'id': identity,
                            'chain_head': chain_head, 'kind': 'review_version', 'origin': 'system',
                            'title': f'审查版本 v{version}', 'status': 'recorded',
                            'detail': _text((item.get('rebuttal') or {}).get('response')),
                            'input_hash': _text(item.get('input_hash'), 128)})
        rebuttal = item.get('rebuttal') if isinstance(item.get('rebuttal'), dict) else {}
        timeline.append({'kind': 'review', 'node_id': node_id, 'version': version, 'timestamp': timestamp,
                         'title': f'审查 v{version}', 'changed_roles': rebuttal.get('changed_roles') or [],
                         'closed_ids': rebuttal.get('closed_ids') or []})
    def event_time(entry):
        try:
            value = datetime.fromisoformat(entry['timestamp'])
            return value.timestamp() if value.tzinfo is not None else float('inf')
        except (TypeError, ValueError, OverflowError, OSError):
            return float('inf')
    timeline.sort(key=event_time)

    insights = build_insights(document, review, history, provenance)
    counts = {origin: sum(node['origin'] == origin for node in nodes)
              for origin in ('deterministic', 'model', 'author', 'source', 'system')}
    counts['unbound'] = unbound
    return {'schema': SCHEMA, 'nodes': nodes, 'edges': edges, 'counts': counts,
            'timeline': timeline, 'coverage': insights['coverage'], 'recheck': insights['recheck'],
            'boundary': '只读证据关系投影；模型建议不等于事实，作者处置不等于问题关闭。'}
