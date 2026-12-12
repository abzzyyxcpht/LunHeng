# Copyright (c) 2026 LunHeng Team. Apache-2.0.
"""Minimal quickstart showing how to attach VerbatimEvidenceRail to any openJiuwen ReActAgent."""
from __future__ import annotations

import asyncio
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from verbatim_evidence_rail import VerbatimEvidenceRail


async def attach_rail_example():
    from openjiuwen.core.single_agent import AgentCard, ReActAgentEvolve

    paragraphs = [
        {'id': 'C1', 'text': 'Clause 4.2 caps vendor aggregate liability at twelve (12) months of paid fees.'},
        {'id': 'C2', 'text': 'Notice of termination for convenience requires at least 60 calendar days.'},
    ]
    agent = ReActAgentEvolve(AgentCard(
        id='contract_auditor_demo',
        name='Contract Auditor',
        description='Any openJiuwen ReActAgent protected by VerbatimEvidenceRail.',
    ))
    rail = VerbatimEvidenceRail(
        paragraphs=paragraphs,
        allowed_tools={'inspect_clause', 'search_clauses'},
        max_tool_calls=6,
    )
    await agent.register_rail(rail)
    print('Registered VerbatimEvidenceRail on', agent.card.id, 'priority=', rail.priority)


if __name__ == '__main__':
    asyncio.run(attach_rail_example())
