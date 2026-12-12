# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Dual-track WorkSwarm SwarmFlow:
Phase 1: map_parallel deterministic checks (ground-truth facts, zero hallucination)
Phase 2: parallel + agent(schema=BLIND_SCHEMA) four specialist roles blind review
Phase 3: deterministic verbatim span gate (quarantine span_unbound)
Phase 4: verify(Reviewer(kind='verdict')) one-vote veto cross-examination (preserve disagreements!)
Phase 5: human(label='author_revision') WAL pause & restart-safe resume
Phase 6: targeted deterministic recheck on changed roles only
"""
import asyncio
import copy
import json

from swarmflow import Reviewer, agent, budget, human, log, map_parallel, parallel, phase, verify
from prototype import engine
from prototype.computed_facts import compute_facts, computed_facts_digest
from prototype.expert_panel import BLIND_SCHEMA, ROLES

META = {
    'name': 'lunheng_agentic_swarm',
    'version': '1.0.0',
    'description': '双轨协同蜂群：确定性基线 → 四角色盲审 → 逐字证据闸门 → 一票否决交叉质询 → 作者人工关口与定向复核',
    'phases': [
        {'title': '确定性事实基线', 'description': '五类确定性核查并行复算（不调用模型）'},
        {'title': '多角色盲审', 'description': 'SwarmFlow 并行派发 4 位专家角色独立盲审'},
        {'title': '逐字证据闸门', 'description': '程序校验每条引文是否逐字存在于冻结原稿'},
        {'title': '一票否决交叉质询', 'description': 'SwarmFlow verify() 交叉质询，任一反对即保留分歧'},
        {'title': '作者补证', 'description': '原生 human 关口暂停与 WAL 重启恢复'},
        {'title': '定向复核', 'description': '仅重算受材料变化影响的确定性规则'},
    ],
}


def _paragraphs_by_id(document):
    return {
        p['id']: p['text']
        for p in (document.get('manuscript') or {}).get('paragraphs', [])
        if isinstance(p, dict) and isinstance(p.get('id'), str) and isinstance(p.get('text'), str)
    }


def _build_blind_prompt(role, document, facts_digest):
    return json.dumps({
        'stage': 'blind_review',
        'role_id': role['id'],
        'role_name': role['name'],
        'mandate': role['mandate'],
        'focus': role['focus'],
        'ignores': role['ignores'],
        'authority_limits': role['authority_limits'],
        'document': document,
        'computed_facts': facts_digest,
        'instruction': (
            '作为独立盲审角色审阅稿件。每条意见必须提供真实存在的 paragraph_id 和至少 8 个字符的逐字连续 quote，'
            '不得改写原文，不得给出录用/拒稿结论。仅输出符合 BLIND_SCHEMA 的 JSON 对象。'
        ),
    }, ensure_ascii=False)


def _build_verify_prompt(reviewer_role, proposal):
    return json.dumps({
        'stage': 'cross_examination_verify',
        'reviewer_role_id': reviewer_role['id'],
        'reviewer_role_name': reviewer_role['name'],
        'reviewer_mandate': reviewer_role['mandate'],
        'proposal': {
            'origin_role': proposal['role_name'],
            'title': proposal['title'],
            'severity': proposal['severity'],
            'paragraph_id': proposal['paragraph_id'],
            'quote': proposal['quote'],
            'reason': proposal['reason'],
            'suggested_action': proposal['suggested_action'],
        },
        'instruction': (
            '请从你的专业职责出发交叉质询上述意见：若证据成立且合理输出 decision="pass"；'
            '若存在反证、越界或逻辑不成立输出 decision="fail" 并写明具体反驳理由 feedback（任一 fail 将保留分歧）。'
        ),
    }, ensure_ascii=False)


async def run(args):
    document = args['document']
    engine.validate_input(document)

    # Phase 1: Deterministic ground-truth facts & 5 rule roles
    phase('确定性事实基线')
    facts = compute_facts(document)
    facts_digest = computed_facts_digest(facts)

    async def check_role(role):
        opinion = await asyncio.to_thread(engine.audit_role, role, copy.deepcopy(document))
        log(json.dumps({
            'operation': 'tool_completed',
            'track': 'deterministic',
            'role': role,
            'result_hash': engine.digest(opinion),
        }, ensure_ascii=False))
        return opinion

    roles = await map_parallel(list(engine.ROLE_NAMES), check_role)
    if any(item is None for item in roles):
        raise ValueError('至少一项确定性规则核验失败，停止汇总。')
    review = engine.assemble_review(document, roles)
    original = args.get('initial_review')
    if original is not None:
        review = engine.restore_review(original, review)

    # Phase 2: Parallel 4-role blind review via native SwarmFlow agent()
    phase('多角色盲审')
    blind_thunks = [
        (lambda r=role: agent(
            _build_blind_prompt(r, document, facts_digest),
            schema=BLIND_SCHEMA,
            label=f"blind_{r['id']}",
            phase='多角色盲审',
        ))
        for role in ROLES
    ]
    blind_raw = await parallel(blind_thunks)

    # Phase 3: Deterministic verbatim span gate
    phase('逐字证据闸门')
    paragraphs = _paragraphs_by_id(document)
    blind_roles_summary = []
    passed_proposals = []
    rejected_proposals = []

    for role, output in zip(ROLES, blind_raw):
        if not isinstance(output, dict):
            blind_roles_summary.append({
                'id': role['id'], 'name': role['name'], 'status': 'unavailable',
                'accepted': 0, 'rejected': 0,
            })
            continue
        accepted_count = 0
        rejected_count = 0
        for item in output.get('findings') or []:
            if not isinstance(item, dict):
                continue
            pid = str(item.get('paragraph_id') or '')
            quote = str(item.get('quote') or '')
            if pid not in paragraphs or len(quote) < 8 or quote not in paragraphs[pid]:
                rejected_count += 1
                rejected_proposals.append({
                    'role_id': role['id'],
                    'role_name': role['name'],
                    'title': str(item.get('title') or '未命名候选'),
                    'paragraph_id': pid,
                    'quote': quote,
                    'reason_code': 'unknown_paragraph' if pid not in paragraphs else 'span_unbound',
                })
                continue
            accepted_count += 1
            passed_proposals.append({
                'id': f"sp_{len(passed_proposals) + 1}",
                'role_id': role['id'],
                'role_name': role['name'],
                'title': str(item.get('title') or ''),
                'severity': str(item.get('severity') or 'medium'),
                'paragraph_id': pid,
                'quote': quote,
                'reason': str(item.get('reason') or ''),
                'suggested_action': str(item.get('suggested_action') or ''),
                'fact_ids': list(item.get('fact_ids') or []),
            })
        blind_roles_summary.append({
            'id': role['id'], 'name': role['name'], 'status': 'completed',
            'accepted': accepted_count, 'rejected': rejected_count,
        })

    gate_stats = {
        'total': len(passed_proposals) + len(rejected_proposals),
        'passed': len(passed_proposals),
        'rejected_unbound': len(rejected_proposals),
    }
    log(json.dumps({'operation': 'verbatim_gate', **gate_stats}, ensure_ascii=False))

    # Phase 4: One-vote veto cross-examination via native SwarmFlow verify()
    phase('一票否决交叉质询')
    verified_findings = []
    disputed_findings = []
    budget_capped = False
    # Cap cross-examination to top 3 distinct proposals to bound token budget cleanly.
    for prop in passed_proposals[:3]:
        rem = budget.remaining()
        if rem is not None and rem <= 0:
            budget_capped = True
            verified_findings.append({
                **prop,
                'verdict': 'budget_capped',
                'status': 'single_source',
                'votes': [],
            })
            continue
        peer_roles = [r for r in ROLES if r['id'] != prop['role_id']][:2]
        reviewers = [
            Reviewer(
                kind='verdict',
                prompt=_build_verify_prompt(peer, prop),
                label=f"verify_{prop['id']}_{peer['id']}",
            )
            for peer in peer_roles
        ]
        try:
            result = await verify(reviewers, label=f"veto_{prop['id']}", phase='一票否决交叉质询')
        except Exception as exc:
            if type(exc).__name__ == 'BudgetExhausted':
                budget_capped = True
                verified_findings.append({
                    **prop,
                    'verdict': 'budget_capped',
                    'status': 'single_source',
                    'votes': [],
                })
                continue
            raise
        votes = [
            {
                'role_id': peer['id'],
                'role_name': peer['name'],
                'decision': 'pass' if vote.decision is True else ('fail' if vote.decision is False else 'undecided'),
                'feedback': vote.feedback,
            }
            for peer, vote in zip(peer_roles, result.votes)
        ]
        entry = {
            **prop,
            'verdict': result.verdict or 'undecided',
            'status': 'corroborated' if result.verdict == 'pass' else ('disputed' if result.verdict == 'fail' else 'single_source'),
            'votes': votes,
        }
        if entry['status'] == 'disputed':
            disputed_findings.append(entry)
        else:
            verified_findings.append(entry)

    swarm_panel = {
        'orchestration': 'workswarm-dual-track-swarmflow',
        'model': args.get('model_name') or 'offline-fixture',
        'facts_hash': facts.get('facts_hash'),
        'blind_roles': blind_roles_summary,
        'gate_stats': gate_stats,
        'verified_findings': verified_findings,
        'disputed_findings': disputed_findings,
        'rejected_proposals': rejected_proposals,
        'budget': {
            'total': budget.total,
            'spent': budget.spent(),
            'remaining': budget.remaining(),
            'capped': budget_capped,
        },
        'caveat': (
            '四位专家角色共享同一模型端点，不是四位独立人类专家；'
            '本蜂群采用 SwarmFlow verify() 一票否决语义，只要任一角色反对即完整保留双方分歧，不做多数决；'
            '所有模型意见均为待人工核查候选，绝不自动关闭确定性规则工单。'
        ),
    }

    # Phase 5: Native WAL human pause / resume
    questions = [f for f in review['findings'] if f['status'] in ('confirmed', 'unverified')]
    if not questions:
        phase('定向复核')
        return {'review': review, 'history': [review], 'swarm_panel': swarm_panel}

    phase('作者补证')
    prompt = json.dumps({
        'question': '确定性事实基线与多角色协同蜂群已完成。请结合逐字证据与分歧论点提交作者回应与修订材料（说明本身不关闭确定性工单）。',
        'questions': [{'id': f['id'], 'title': f['title'], 'status': f['status']} for f in questions],
        'review': review,
        'swarm_panel': swarm_panel,
    }, ensure_ascii=False, sort_keys=True)
    raw = await human(prompt, label='author_revision')
    if raw is None:
        raise ValueError('未取得有效作者回应，停止复核。')
    answer = json.loads(raw)
    revision = answer['input']
    engine.validate_input(revision)

    # Phase 6: Targeted deterministic recheck
    phase('定向复核')
    updated = engine.rebuttal(review, revision, answer['response'])
    log(json.dumps({
        'operation': 'targeted_recheck',
        'changed_roles': updated['rebuttal']['changed_roles'],
        'closed_ids': updated['rebuttal']['closed_ids'],
        'result_hash': updated['integrity']['result_hash'],
    }, ensure_ascii=False))
    return {'review': updated, 'history': [review, updated], 'swarm_panel': swarm_panel}
