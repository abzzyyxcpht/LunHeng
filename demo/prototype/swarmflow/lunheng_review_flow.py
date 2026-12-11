# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Executable SwarmFlow: real parallel tools, human pause and revision checks.

This workflow has no LLM agents or simulated debate. SwarmFlow supplies the
async runtime, native phase/progress events, parallel barrier and human journal.
"""
import asyncio
import copy
import json

from swarmflow import human, log, map_parallel, phase
from prototype import engine

META = {
    'name': 'lunheng_review',
    'version': '2.0.0',
    'description': '并行规则核验 → 作者补证 → 定向复核；不调用模型、不模拟专家辩论',
    'phases': [
        {'title': '并行规则核验', 'description': '五项独立的确定性证据检查'},
        {'title': '作者补证', 'description': '等待作者说明与修订材料，原生 human 轮次可恢复'},
        {'title': '定向复核', 'description': '重新核对受材料变化影响的规则'},
        {'title': '结果交付', 'description': '交付可校验的审计历史'},
    ],
}


async def run(args):
    document = args['document']
    engine.validate_input(document)
    phase('并行规则核验')

    async def check(role):
        opinion = await asyncio.to_thread(engine.audit_role, role, copy.deepcopy(document))
        log(json.dumps({'operation': 'tool_completed', 'role': role,
                        'method': 'deterministic-evidence-check',
                        'result_hash': engine.digest(opinion)}, ensure_ascii=False))
        return opinion

    roles = await map_parallel(list(engine.ROLE_NAMES), check)
    if any(item is None for item in roles):
        raise ValueError('至少一项规则核验失败，停止汇总。')
    review = engine.assemble_review(document, roles)
    original = args.get('initial_review')
    if original is not None:
        review = engine.restore_review(original, review)

    questions = [f for f in review['findings'] if f['status'] in ('confirmed', 'unverified')]
    if not questions:
        phase('结果交付')
        return {'review': review, 'history': [review]}

    phase('作者补证')
    prompt = json.dumps({
        'question': '请核对以下问题，提交作者说明；有修订材料时一并提交。说明本身不关闭问题。',
        'questions': [{'id': f['id'], 'title': f['title'], 'status': f['status']} for f in questions],
        'review': review,
    }, ensure_ascii=False, sort_keys=True)
    raw = await human(prompt, label='author_revision')
    if raw is None:
        raise ValueError('未取得有效作者回应，停止复核。')
    answer = json.loads(raw)
    revision = answer['input']
    engine.validate_input(revision)
    phase('定向复核')
    updated = engine.rebuttal(review, revision, answer['response'])
    log(json.dumps({'operation': 'targeted_recheck',
                    'changed_roles': updated['rebuttal']['changed_roles'],
                    'closed_ids': updated['rebuttal']['closed_ids'],
                    'result_hash': updated['integrity']['result_hash']}, ensure_ascii=False))
    phase('结果交付')
    return {'review': updated, 'history': [review, updated]}
