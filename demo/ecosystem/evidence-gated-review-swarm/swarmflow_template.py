# Copyright (c) 2026 LunHeng Team. Apache-2.0.
"""Domain-Agnostic Reusable openJiuwen WorkSwarm SwarmFlow Template.

Pattern:
  Phase 1: Deterministic Baseline (`map_parallel` — zero hallucination checks)
  Phase 2: Multi-Role Blind Review (`parallel` + `agent(schema=...)` — isolated roles)
  Phase 3: Verbatim Evidence Gate (quarantines `span_unbound` hallucinations)
  Phase 4: One-Vote Veto Cross-Examination (`verify(Reviewer(kind='verdict'))` — preserves dissent)
  Phase 5: Durable Human-in-the-Loop Pause & Resume (`human()` WAL + `BudgetLedger`)

Applicable across academic manuscripts, legal contracts, financial filings, and code PR audits.
Zero UI dependencies and zero LunHeng-specific imports.
"""
from __future__ import annotations

import json
import re
from typing import Any

from swarmflow import (
    Reviewer,
    agent,
    budget,
    human,
    log,
    map_parallel,
    parallel,
    phase,
    verify,
)

META = {
    'name': 'evidence_gated_review_swarm',
    'version': '2.0.0',
    'description': '通用双轨逐字闸门与一票否决蜂群模板（v2.0.0 / LunHeng V7 兼容，适用科研论文、法务合同、财报审计与代码评审）',
    'phases': [
        {'title': 'deterministic_baseline', 'description': '确定性规则基线扫描'},
        {'title': 'blind_parallel_review', 'description': '多角色独立盲审'},
        {'title': 'verbatim_evidence_gate', 'description': '逐字证据闸门拦截 span_unbound'},
        {'title': 'one_vote_veto_verify', 'description': '一票否决交叉质询并保留分歧'},
        {'title': 'human_adjudication', 'description': 'WAL 持久化人工审批关口'},
    ],
}

BLIND_REVIEW_SCHEMA = {
    'type': 'object',
    'properties': {
        'findings': {
            'type': 'array',
            'items': {
                'type': 'object',
                'properties': {
                    'title': {'type': 'string'},
                    'severity': {'type': 'string', 'enum': ['high', 'medium', 'low']},
                    'paragraph_id': {'type': 'string'},
                    'quote': {'type': 'string'},
                    'reason': {'type': 'string'},
                    'suggested_action': {'type': 'string'},
                },
                'required': ['title', 'severity', 'paragraph_id', 'quote', 'reason', 'suggested_action'],
            },
        },
        'limitations': {'type': 'array', 'items': {'type': 'string'}},
    },
    'required': ['findings', 'limitations'],
}


def _norm_ws(text: str) -> str:
    return re.sub(r'\s+', ' ', str(text or '').strip())


def _check_rule_pack(rule: dict[str, Any], paragraphs: list[dict[str, Any]]) -> dict[str, Any]:
    """Run one deterministic keyword/regex baseline check across document paragraphs."""
    pattern = re.compile(str(rule.get('pattern') or ''), re.I) if rule.get('pattern') else None
    hits = []
    if pattern:
        for p in paragraphs:
            m = pattern.search(str(p.get('text') or ''))
            if m:
                hits.append({
                    'paragraph_id': p['id'],
                    'quote': m.group(0),
                    'rule_id': rule['id'],
                    'rule_name': rule['name'],
                })
    return {'rule_id': rule['id'], 'rule_name': rule['name'], 'hits': hits}


async def run(args: dict[str, Any]) -> dict[str, Any]:
    document = args['document']
    paragraphs = list(document.get('paragraphs') or [])
    by_id = {str(p['id']): str(p.get('text') or '') for p in paragraphs}
    rules = list(args.get('deterministic_rules') or [])
    roles = list(args.get('roles') or [])

    # Phase 1: Deterministic baseline track via map_parallel
    phase('deterministic_baseline')

    async def _run_rule(rule: dict[str, Any]):
        return _check_rule_pack(rule, paragraphs)

    baseline_results = await map_parallel(rules, _run_rule) if rules else []

    # Phase 2: Blind multi-role semantic review via parallel + agent(schema=...)
    phase('blind_parallel_review')

    async def _run_role(role: dict[str, Any]):
        prompt = json.dumps({
            'stage': 'blind_review',
            'role_id': role['id'],
            'role_name': role['name'],
            'focus': role.get('focus', ''),
            'document_title': document.get('title', 'Untitled'),
            'paragraphs': paragraphs,
        }, ensure_ascii=False)
        res = await agent(
            prompt,
            label=f"blind_{role['id']}",
            phase='blind_parallel_review',
            schema=BLIND_REVIEW_SCHEMA,
        )
        return {'role': role, 'result': res}

    blind_outputs = await parallel([lambda r=role: _run_role(r) for role in roles])

    # Phase 3: Verbatim Evidence Gate (zero-hallucination filter)
    phase('verbatim_evidence_gate')
    passed_proposals: list[dict[str, Any]] = []
    rejected_proposals: list[dict[str, Any]] = []
    seq = 0
    for item in blind_outputs:
        role = item['role']
        res = item['result']
        structured = res if isinstance(res, dict) else (getattr(res, 'structured', None) if not getattr(res, 'skipped', False) else None)
        for cand in (structured.get('findings') or [] if isinstance(structured, dict) else []):
            pid = str(cand.get('paragraph_id') or '').strip()
            quote = str(cand.get('quote') or '').strip()
            src = by_id.get(pid, '')
            matched = bool(src and quote and (quote in src or _norm_ws(quote) in _norm_ws(src)))
            if not matched:
                rejected_proposals.append({
                    'role_id': role['id'],
                    'role_name': role['name'],
                    'title': str(cand.get('title') or ''),
                    'paragraph_id': pid,
                    'quote': quote[:200],
                    'reason_code': 'span_unbound',
                })
                continue
            seq += 1
            passed_proposals.append({
                'id': f'prop_{seq}',
                'role_id': role['id'],
                'role_name': role['name'],
                'title': str(cand.get('title') or ''),
                'severity': str(cand.get('severity') or 'medium'),
                'paragraph_id': pid,
                'quote': quote,
                'reason': str(cand.get('reason') or ''),
                'suggested_action': str(cand.get('suggested_action') or ''),
            })
    gate_stats = {
        'total': len(passed_proposals) + len(rejected_proposals),
        'passed': len(passed_proposals),
        'rejected_unbound': len(rejected_proposals),
    }
    log(json.dumps({'event': 'verbatim_gate', **gate_stats}, ensure_ascii=False))

    # Phase 4: One-Vote Veto Cross-Examination via native SwarmFlow verify()
    phase('one_vote_veto_verify')
    verified_findings: list[dict[str, Any]] = []
    disputed_findings: list[dict[str, Any]] = []
    budget_capped = False
    for prop in passed_proposals[:3]:
        rem = budget.remaining()
        if rem is not None and rem <= 0:
            budget_capped = True
            verified_findings.append({**prop, 'verdict': 'budget_capped', 'status': 'single_source', 'votes': []})
            continue
        peers = [r for r in roles if r['id'] != prop['role_id']][:2]
        reviewers = [
            Reviewer(
                kind='verdict',
                prompt=json.dumps({
                    'stage': 'cross_examination_verify',
                    'reviewer_role_id': peer['id'],
                    'reviewer_role_name': peer['name'],
                    'proposal': prop,
                    'source_paragraph': by_id.get(prop['paragraph_id'], ''),
                }, ensure_ascii=False),
                label=f"verify_{prop['id']}_{peer['id']}",
            )
            for peer in peers
        ]
        try:
            ver = await verify(reviewers, label=f"veto_{prop['id']}", phase='one_vote_veto_verify')
        except Exception as exc:
            if type(exc).__name__ == 'BudgetExhausted':
                budget_capped = True
                verified_findings.append({**prop, 'verdict': 'budget_capped', 'status': 'single_source', 'votes': []})
                continue
            raise
        votes = [
            {
                'role_id': peer['id'],
                'role_name': peer['name'],
                'decision': 'pass' if v.decision is True else ('fail' if v.decision is False else 'undecided'),
                'feedback': v.feedback,
            }
            for peer, v in zip(peers, ver.votes)
        ]
        entry = {
            **prop,
            'verdict': ver.verdict or 'undecided',
            'status': 'corroborated' if ver.verdict == 'pass' else ('disputed' if ver.verdict == 'fail' else 'single_source'),
            'votes': votes,
        }
        (disputed_findings if entry['status'] == 'disputed' else verified_findings).append(entry)

    # Phase 5: Durable Human-in-the-Loop WAL Checkpoint
    phase('human_adjudication')
    decision_payload = json.dumps({
        'baseline': baseline_results,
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
    }, ensure_ascii=False)
    human_reply = await human(decision_payload, label='human_adjudication', phase='human_adjudication')
    try:
        parsed_reply = json.loads(human_reply) if isinstance(human_reply, str) else {'response': str(human_reply)}
    except ValueError:
        parsed_reply = {'response': str(human_reply)}

    return {
        'status': 'completed',
        'baseline': baseline_results,
        'gate_stats': gate_stats,
        'verified_findings': verified_findings,
        'disputed_findings': disputed_findings,
        'rejected_proposals': rejected_proposals,
        'human_decision': parsed_reply,
        'budget': {
            'total': budget.total,
            'spent': budget.spent(),
            'remaining': budget.remaining(),
            'capped': budget_capped,
        },
    }
