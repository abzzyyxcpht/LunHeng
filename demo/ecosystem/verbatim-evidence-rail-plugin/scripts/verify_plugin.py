# Copyright (c) 2026 LunHeng Team. Apache-2.0.
"""Offline standalone self-test for VerbatimEvidenceRail openJiuwen AgentRail Plugin."""
from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from types import SimpleNamespace

PLUGIN_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN_DIR))

from openjiuwen.core.single_agent.rail.base import AgentRail
from verbatim_evidence_rail import VerbatimEvidenceRail


async def _run_checks() -> dict:
    # Cross-domain fixture: legal contract + financial filing paragraphs (zero LunHeng dependency)
    paragraphs = [
        {'id': 'C1', 'text': 'Clause 4.2 caps vendor aggregate liability at twelve (12) months of paid fees.', 'source_path': 'msa.docx'},
        {'id': 'F1', 'text': 'FY2025 operating margin expanded by 140 bps to 18.4% year-over-year.', 'source_path': '10k.pdf'},
    ]
    rail = VerbatimEvidenceRail(
        paragraphs=paragraphs,
        allowed_tools={'inspect_clause'},
        max_tool_calls=2,
        secret_to_redact='sk-secret-demo-token',
    )
    assert isinstance(rail, AgentRail), 'VerbatimEvidenceRail must inherit native openJiuwen AgentRail'

    # 1. Tool allowlist block
    blocked_tool = False
    try:
        await rail.before_tool_call(SimpleNamespace(inputs=SimpleNamespace(tool_name='shell_exec', tool_call_id='c0')))
    except PermissionError:
        blocked_tool = True
    assert blocked_tool, 'Disallowed tool must raise PermissionError'

    # 2. Tool call allowed + secret redaction + budget cap
    for idx in (1, 2):
        inp = SimpleNamespace(tool_name='inspect_clause', tool_call_id=f'c{idx}', tool_result=f'ok sk-secret-demo-token #{idx}')
        await rail.before_tool_call(SimpleNamespace(inputs=inp))
        await rail.after_tool_call(SimpleNamespace(inputs=inp))
        assert 'sk-secret-demo-token' not in inp.tool_result

    budget_blocked = False
    try:
        await rail.before_tool_call(SimpleNamespace(inputs=SimpleNamespace(tool_name='inspect_clause', tool_call_id='c3')))
    except RuntimeError:
        budget_blocked = True
    assert budget_blocked, 'Exceeding max_tool_calls must raise RuntimeError'

    # 3. Model response: 1 valid verbatim quote + 1 hallucinated span_unbound quote + 1 authority boundary violation
    payload = json.dumps({
        'answer': '已自动结案，核查发现 Clause 4.2 限制了责任上限。',
        'citations': [
            {'paragraph_id': 'C1', 'quote': 'caps vendor aggregate liability at twelve (12) months of paid fees'},
            {'paragraph_id': 'F1', 'quote': 'operating margin reached 99.9% in FY2025'},
        ],
    }, ensure_ascii=False)
    resp = SimpleNamespace(content=payload)
    await rail.before_model_call(SimpleNamespace(inputs=SimpleNamespace()))
    await rail.after_model_call(SimpleNamespace(inputs=SimpleNamespace(model_response=resp)))
    await rail.after_invoke(SimpleNamespace(context_engine=SimpleNamespace(token_count=612)))

    audit = rail.report.to_dict()
    assert audit['citations_verified'] == 1
    assert audit['citations_rejected'] == 1
    assert audit['authority_violations'] == 2  # 1 disallowed tool + 1 unauthorized closure text
    assert '[护栏拦截：越权表述]' in resp.content
    assert audit['context_budget']['used_tokens'] == 612
    return {
        'schema': 'openjiuwen.plugin-verification.v1',
        'plugin': 'verbatim-evidence-rail-plugin',
        'verified_at_utc': datetime.now(timezone.utc).isoformat(),
        'inherits_openjiuwen_agent_rail': True,
        'provider_calls': 0,
        'checks': {
            'tool_allowlist_enforced': blocked_tool,
            'tool_budget_cap_enforced': budget_blocked,
            'secret_redacted': True,
            'verbatim_citation_verified': audit['citations_verified'],
            'span_unbound_quarantined': audit['citations_rejected'],
            'authority_violations_caught': audit['authority_violations'],
            'context_tokens_captured': audit['context_budget']['used_tokens'],
        },
        'ok': True,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=None)
    args = parser.parse_args()
    result = asyncio.run(_run_checks())
    text = json.dumps(result, ensure_ascii=False, indent=2) + '\n'
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding='utf-8')
    print(text, end='')


if __name__ == '__main__':
    main()
