# Copyright (c) 2026 LunHeng Team. Apache-2.0.
"""Offline standalone verification of Evidence-Gated Review SwarmSkill on real WorkSwarm engine.

Demonstrates cross-domain reuse on an Enterprise Cloud MSA legal contract (zero LunHeng dependency):
  - map_parallel deterministic baseline
  - parallel + agent() blind multi-role review
  - Verbatim Evidence Gate intercepting injected span_unbound hallucination
  - verify(Reviewer(kind='verdict')) one-vote veto dissent preservation
  - human() WAL pause + resume with 0 duplicate LLM calls on replay
  - BudgetLedger token accounting
"""
from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile

from openjiuwen.agent_teams.workflow.engine.backends.base import AgentBackend, AgentResult
from openjiuwen.agent_teams.workflow.engine.budget import BudgetLedger
from openjiuwen.agent_teams.workflow.engine.errors import WorkflowAborted
from openjiuwen.agent_teams.workflow.engine.runner import run_workflow

SKILL_DIR = Path(__file__).resolve().parents[1]
FLOW_PATH = SKILL_DIR / 'swarmflow_template.py'
SAMPLE_PATH = SKILL_DIR / 'examples' / 'contract_audit_sample.json'


class CrossDomainFixtureBackend(AgentBackend):
    def __init__(self, *, human_answer: str | None = None):
        super().__init__()
        self.human_answer = human_answer
        self.llm_calls = 0
        self.paused_payload = None
        self.sessions: set[str] = set()

    def _bill(self, tokens: int):
        for ledger in (self.budget, self.workflow_budget):
            if ledger is not None:
                ledger.add(tokens)

    async def run(self, prompt, opts, schema_json, *, call_key=None):
        self.llm_calls += 1
        data = json.loads(prompt)
        stage = data.get('stage')
        if stage == 'blind_review':
            role_id = data.get('role_id')
            if role_id == 'commercial_risk':
                structured = {
                    'findings': [
                        {
                            'title': '24 个月长周期自动续约锁定期过长',
                            'severity': 'high',
                            'paragraph_id': 'C2',
                            'quote': 'automatically renews for successive 24-month terms unless written notice is delivered 90 days prior',
                            'reason': '默认自动续约 24 个月且需提前 90 天书面通知，存在高锁定风险。',
                            'suggested_action': '改为 12 个月续约期或双方书面确认后续约。',
                        },
                        {
                            'title': '故意注入的幻觉违约金条款（验证逐字闸门拦截）',
                            'severity': 'high',
                            'paragraph_id': 'C1',
                            'quote': 'Customer must pay 500% liquidated damages upon early termination',
                            'reason': '测试逐字闸门拦截原文不存在的引文。',
                            'suggested_action': '应被逐字闸门拦截。',
                        },
                    ],
                    'limitations': ['离线跨领域自检夹具。'],
                }
            elif role_id == 'liability_counsel':
                structured = {
                    'findings': [
                        {
                            'title': '责任上限覆盖范围需确认间接损失排除项',
                            'severity': 'medium',
                            'paragraph_id': 'C1',
                            'quote': 'Vendor aggregate liability under this Agreement shall not exceed the fees paid in the preceding twelve (12) months',
                            'reason': '需确认数据泄露例外是否不受 12 个月费用上限限制。',
                            'suggested_action': '明示数据泄露与知识产权侵权为无上限例外。',
                        }
                    ],
                    'limitations': [],
                }
            else:
                structured = {'findings': [], 'limitations': []}
            self._bill(160)
            return AgentResult(text=json.dumps(structured, ensure_ascii=False), structured=structured, tokens=160)

        if stage == 'cross_examination_verify':
            prop = data.get('proposal') or {}
            reviewer = data.get('reviewer_role_id')
            if '责任上限' in prop.get('title', '') and reviewer == 'commercial_risk':
                res = {
                    'decision': 'fail',
                    'feedback': '原文 C1 已写明 except for willful misconduct or data breach，数据泄露已属例外，保留分歧供法务最终决定。',
                }
            else:
                res = {
                    'decision': 'pass',
                    'feedback': '逐字条款核对成立，认同该风险提示。',
                }
            self._bill(85)
            return AgentResult(text=json.dumps(res, ensure_ascii=False), structured=res, tokens=85)

        return AgentResult(skipped=True, tokens=0)

    async def open_session(self, *, kind, instructions, opts, fork_data=None, member_name=None):
        sid = str(len(self.sessions))
        self.sessions.add(sid)
        return sid

    async def send_turn(self, session_id, prompt, opts, schema_json, *, history=(), correlation_id=None):
        self.paused_payload = json.loads(prompt)
        if self.human_answer is None:
            raise WorkflowAborted(reason='pause')
        return AgentResult(text=self.human_answer, tokens=0)

    async def close_session(self, session_id):
        self.sessions.discard(session_id)

    async def aclose(self):
        self.sessions.clear()


async def _verify() -> dict:
    sample_args = json.loads(SAMPLE_PATH.read_text(encoding='utf-8'))
    with tempfile.TemporaryDirectory(prefix='swarmskill-verify-') as tmp:
        folder = Path(tmp)
        journal = folder / 'journal.json'
        wal = folder / 'journal.json.wal'

        # Phase A: Start until human() WAL pause
        b1 = CrossDomainFixtureBackend(human_answer=None)
        paused = False
        try:
            await run_workflow(
                str(FLOW_PATH),
                args=sample_args,
                backend=b1,
                strict=True,
                journal_path=str(journal),
                wal_path=str(wal),
                run_id='swarmskill_verify_01',
                budget=BudgetLedger(total=10000),
                workflow_budget=BudgetLedger(total=10000),
            )
        except WorkflowAborted as exc:
            paused = (exc.reason == 'pause')
        assert paused and b1.paused_payload is not None, 'SwarmFlow must pause cleanly at human() WAL gate'
        assert b1.paused_payload['gate_stats'] == {'total': 3, 'passed': 2, 'rejected_unbound': 1}
        assert len(b1.paused_payload['disputed_findings']) == 1, 'One-vote veto must preserve dissent'

        # Phase B: Resume from WAL journal -> assert 0 duplicate LLM calls!
        b2 = CrossDomainFixtureBackend(
            human_answer=json.dumps({'decision': 'revise_section_7_1', 'reviewer': 'legal_lead'}, ensure_ascii=False)
        )
        final = await run_workflow(
            str(FLOW_PATH),
            args=sample_args,
            backend=b2,
            strict=True,
            journal_path=str(journal),
            resume=str(journal),
            wal_path=str(wal),
            run_id='swarmskill_verify_01',
            budget=BudgetLedger(total=10000),
            workflow_budget=BudgetLedger(total=10000),
        )
        assert final['status'] == 'completed'
        assert b2.llm_calls == 0, f'WAL resume must replay cached votes with 0 duplicate LLM calls, got {b2.llm_calls}'
        assert final['human_decision']['decision'] == 'revise_section_7_1'
        return {
            'schema': 'openjiuwen.swarmskill-verification.v2',
            'swarmskill': 'evidence-gated-review-swarm',
            'version': '2.0.0',
            'verified_at_utc': datetime.now(timezone.utc).isoformat(),
            'domain_fixture': 'Enterprise Cloud MSA Legal Contract (cross-domain proof)',
            'phase1_llm_calls': b1.llm_calls,
            'wal_resume_llm_calls': b2.llm_calls,
            'gate_stats': final['gate_stats'],
            'verified_findings': len(final['verified_findings']),
            'disputed_findings_preserved': len(final['disputed_findings']),
            'budget': final['budget'],
            'ok': True,
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=None)
    args = parser.parse_args()
    result = asyncio.run(_verify())
    text = json.dumps(result, ensure_ascii=False, indent=2) + '\n'
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding='utf-8')
    print(text, end='')


if __name__ == '__main__':
    main()
