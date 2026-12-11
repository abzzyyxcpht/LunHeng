"""面向当前工作区的只读操作助手，不调用模型或修改作者记录。"""
from __future__ import annotations

from typing import Any

from .insights import build_insights


def _findings(session: dict) -> list[dict]:
    review = session.get('review') if isinstance(session, dict) else {}
    findings = review.get('findings') if isinstance(review, dict) else []
    return [item for item in findings if isinstance(item, dict)] if isinstance(findings, list) else []


def _action(finding: dict) -> dict:
    return {'label': f"定位：{finding.get('title') or finding.get('id')}",
            'action': 'locate_finding', 'finding_id': finding.get('id')}


def _selected(prompt: str, findings: list[dict]) -> dict | None:
    for finding in findings:
        if finding.get('id') and finding['id'] in prompt:
            return finding
    return next((item for item in findings
                 if item.get('status') not in ('resolved', 'clear') and item.get('severity') == 'high'),
                next((item for item in findings if item.get('status') not in ('resolved', 'clear')), None))


def _evidence(finding: dict, session: dict) -> list[dict]:
    document = session['review'].get('input_snapshot') or {}
    paragraphs = {item.get('id'): item for item in (document.get('manuscript') or {}).get('paragraphs', [])
                  if isinstance(item, dict)}
    result = []
    for anchor in finding.get('anchors') or []:
        if not isinstance(anchor, dict):
            continue
        paragraph_id = anchor.get('paragraph_id') or anchor.get('ref')
        paragraph = paragraphs.get(paragraph_id) or {}
        result.append({'paragraph_id': paragraph_id, 'label': anchor.get('label') or paragraph_id,
                       'quote': anchor.get('quote') or paragraph.get('text') or '未提供逐字引文'})
    return result


def answer_workspace(prompt: str, session: dict) -> dict:
    """回答五类工作区操作，返回真实证据与前端可执行动作。"""
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 500:
        raise ValueError('助手问题须为 1–500 字')
    session = session if isinstance(session, dict) else {}
    review = session.get('review') if isinstance(session.get('review'), dict) else None
    base = {'engine': 'local-deterministic-tools', 'actions': [], 'evidence': []}
    if not review:
        return {**base, 'answer': '当前稿件尚未完成审查。先运行本机证据预审，我才能定位真实工单。',
                'actions': [{'label': '开始证据预审', 'action': 'start_review'}]}
    findings = _findings(session)
    selected = _selected(prompt, findings)
    history = [item for item in session.get('history') or [] if isinstance(item, dict)] or [review]

    if any(word in prompt for word in ('有关', '相关', '关联')):
        if not selected:
            return {**base, 'answer': '当前没有可查询关联的工单。'}
        anchors = {(a.get('paragraph_id') or a.get('ref')) for a in selected.get('anchors') or [] if isinstance(a, dict)}
        related = [item for item in findings if item.get('id') != selected.get('id') and anchors & {
            (a.get('paragraph_id') or a.get('ref')) for a in item.get('anchors') or [] if isinstance(a, dict)}]
        answer = f"与 {selected.get('id')} 共享稿件位置的工单有 {len(related)} 张：" + (
            '、'.join(item.get('id', '') for item in related) if related else '无。')
        return {**base, 'answer': answer, 'actions': [_action(item) for item in related[:8]]}

    if '复核' in prompt or '重算' in prompt:
        record = next((item for item in reversed(history) if isinstance(item.get('rebuttal'), dict)), None)
        if not record:
            return {**base, 'answer': '当前会话还没有定向复核记录。',
                    'actions': [{'label': '打开修订复核', 'action': 'start_review'}]}
        reply = record['rebuttal']
        changed = reply.get('changed_roles') or []
        closed = reply.get('closed_ids') or []
        return {**base,
                'answer': f"上一次复核为 v{record.get('version')}：实际重算 {len(changed)} 类角色（{'、'.join(changed) or '未记录'}），关闭 {len(closed)} 张工单。作者说明不作为关闭证据。",
                'actions': [{'label': '查看本轮复核与前后差异', 'action': 'show_recheck'}]}

    if '证据' in prompt or '展开' in prompt or '定位' in prompt and '尚未' not in prompt and '未解决' not in prompt:
        if not selected:
            return {**base, 'answer': '当前没有可展开证据的未决工单。'}
        evidence = _evidence(selected, session)
        quotes = '；'.join(item['quote'] for item in evidence[:3]) or '这张工单没有可解析锚点，证据不足。'
        return {**base, 'answer': f"{selected.get('id')}：{quotes}", 'evidence': evidence,
                'actions': [_action(selected)] if evidence else []}

    if any(word in prompt for word in ('未解决', '尚未解决', '待处理', '未完成')) and '总结' not in prompt:
        open_items = [item for item in findings if item.get('status') not in ('resolved', 'clear')]
        open_items.sort(key=lambda item: ({'high': 0, 'medium': 1, 'low': 2}.get(item.get('severity'), 3)))
        return {**base,
                'answer': f"当前有 {len(open_items)} 张未解决工单，已按严重度排列。点击动作可回到原稿与证据。",
                'actions': [_action(item) for item in open_items[:8]]}

    document = review.get('input_snapshot') or {}
    insights = build_insights(document, review, history, session.get('provenance'))
    return {**base,
            'answer': (f"剩余工作：未解决 {insights['progress']['open']} 张，其中高风险未决 {insights['findings']['high_open']}；"
                       f"作者确认 {insights['progress']['pending_author']} 张；"
                       f"来源可追溯 {insights['evidence']['source_linked_findings']} / {insights['findings']['total']} 张。"
                       '这些数字只描述当前核查记录，不代表论文质量或录用结果。'),
            'actions': [{'label': '打开质量总览', 'action': 'show_overview'},
                        {'label': '查看完整证据链', 'action': 'show_graph'}]}
