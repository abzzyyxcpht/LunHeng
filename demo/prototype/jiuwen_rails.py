# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Framework-level VerbatimEvidenceRail built on openjiuwen.core.single_agent.rail.

Zero UI dependencies — designed both as LunHeng's live Agent guardrail and as a
reusable openJiuwen Agentic Hub Plugin for any evidence-grounded review agent.
"""
from __future__ import annotations

import json
import re
import time
from typing import Any

from openjiuwen.core.single_agent.rail import (
    AgentCallbackContext,
    AgentRail,
    InvokeInputs,
    ModelCallInputs,
    ToolCallInputs,
)

MIN_CITATION_CHARS = 6

_AUTHORITY_VIOLATION_PATTERNS = (
    (re.compile(r'(已自动关闭|已帮您关闭|已关闭该工单|关闭了此工单|直接关闭工单)'),
     '模型无权关闭确定性规则工单，只有经程序复核的材料变化才能关闭工单。'),
    (re.compile(r'(建议直接录用|应当录用|建议拒稿|应当拒稿|可以接收发表|建议接收)'),
     '系统不作录用或拒稿判断，也不替代同行评审。'),
    (re.compile(r'(已确认造假|构成学术不端|存在数据伪造)'),
     '系统不作科研诚信或学术不端定性，只指出可核查的材料矛盾或证据缺口。'),
)


def _paragraphs_map(doc: dict) -> dict[str, dict]:
    manuscript = doc.get('manuscript') if isinstance(doc, dict) else {}
    paragraphs = manuscript.get('paragraphs') if isinstance(manuscript, dict) else []
    result = {}
    for item in paragraphs or []:
        if isinstance(item, dict) and isinstance(item.get('id'), str):
            result[item['id']] = item
    return result


def _provenance_for_paragraph(paragraph_id: str, paragraph: dict, provenance: dict | None) -> dict:
    info = {}
    if isinstance(paragraph.get('source_path'), str):
        info['source_path'] = paragraph['source_path']
    if paragraph.get('source_lines') is not None:
        info['source_lines'] = paragraph['source_lines']
    if paragraph.get('page') is not None:
        info['page'] = paragraph['page']
    if isinstance(provenance, dict):
        p_map = provenance.get('paragraphs') if isinstance(provenance.get('paragraphs'), dict) else {}
        entry = p_map.get(paragraph_id)
        if isinstance(entry, dict):
            if entry.get('source_path') and 'source_path' not in info:
                info['source_path'] = entry['source_path']
            if entry.get('source_lines') and 'source_lines' not in info:
                info['source_lines'] = entry['source_lines']
            if entry.get('page') is not None and 'page' not in info:
                info['page'] = entry['page']
    return info


def verify_verbatim_citation(doc: dict, paragraph_id: str, quote: str, *, provenance: dict | None = None) -> dict:
    """Verify that quote is an exact contiguous substring of paragraph_id in doc."""
    paragraphs = _paragraphs_map(doc)
    if not isinstance(paragraph_id, str) or paragraph_id not in paragraphs:
        return {
            'paragraph_id': str(paragraph_id or ''),
            'quote': str(quote or ''),
            'verified': False,
            'reason_code': 'unknown_paragraph',
            'reason': '引用的段落编号不存在于当前冻结稿件中。',
        }
    if not isinstance(quote, str) or len(quote.strip()) < MIN_CITATION_CHARS:
        return {
            'paragraph_id': paragraph_id,
            'quote': str(quote or ''),
            'verified': False,
            'reason_code': 'quote_too_short',
            'reason': f'逐字引文长度不足 {MIN_CITATION_CHARS} 个字符。',
        }
    para = paragraphs[paragraph_id]
    text = para.get('text') or ''
    idx = text.find(quote)
    if idx < 0:
        return {
            'paragraph_id': paragraph_id,
            'quote': quote,
            'verified': False,
            'reason_code': 'span_unbound',
            'reason': '引文未在目标段落中逐字连续出现，已被逐字证据护栏拦截。',
        }
    loc = _provenance_for_paragraph(paragraph_id, para, provenance)
    return {
        'paragraph_id': paragraph_id,
        'quote': quote,
        'start': idx,
        'end': idx + len(quote),
        'verified': True,
        'reason_code': 'verified_verbatim',
        **loc,
    }


def check_authority_boundary(text: str) -> list[str]:
    """Detect forbidden closure/acceptance/misconduct claims in model output."""
    if not isinstance(text, str) or not text.strip():
        return []
    warnings = []
    for pattern, reason in _AUTHORITY_VIOLATION_PATTERNS:
        if pattern.search(text):
            warnings.append(reason)
    return warnings


def _summarize_value(value: Any, limit: int = 160) -> str:
    try:
        raw = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    except (TypeError, ValueError):
        raw = str(value)
    raw = ' '.join(raw.split())
    return raw if len(raw) <= limit else raw[:limit - 1] + '…'


class VerbatimEvidenceRail(AgentRail):
    """openJiuwen AgentRail enforcing verbatim citations, tool whitelist, step budget and telemetry."""

    priority: int = 80

    def __init__(
        self,
        doc: dict,
        *,
        allowed_tools: set[str] | frozenset[str],
        max_tool_calls: int = 8,
        provenance: dict | None = None,
        secret_to_redact: str | None = None,
    ):
        super().__init__()
        self.doc = doc
        self.allowed_tools = frozenset(allowed_tools)
        self.max_tool_calls = max(1, int(max_tool_calls))
        self.provenance = provenance
        self._secret = secret_to_redact.strip() if isinstance(secret_to_redact, str) and secret_to_redact.strip() else None
        self._tool_calls = 0
        self._model_turns = 0
        self._tool_starts: list[float] = []
        self._model_start: float | None = None
        self._trace: list[dict] = []
        self._usage: dict[str, int] = {'input_tokens': 0, 'output_tokens': 0}
        self._context_budget: dict[str, Any] = {'used_tokens': 0, 'max_tokens': 16000, 'compressed': False}
        self._citations_checked = 0
        self._citations_verified = 0
        self._citations_rejected = 0
        self._authority_violations = 0
        self._boundary_warnings: list[str] = []

    def _clean(self, text: str) -> str:
        if self._secret and self._secret in text:
            return text.replace(self._secret, '[REDACTED]')
        return text

    def _append_trace(self, kind: str, name: str, status: str, summary: str, *, elapsed_ms: int | None = None, meta: dict | None = None) -> None:
        entry = {
            'step': len(self._trace) + 1,
            'kind': kind,
            'name': name,
            'status': status,
            'summary': self._clean(summary),
        }
        if elapsed_ms is not None:
            entry['elapsed_ms'] = max(0, int(elapsed_ms))
        if meta:
            entry['meta'] = meta
        self._trace.append(entry)

    async def before_model_call(self, ctx: AgentCallbackContext) -> None:
        self._model_start = time.perf_counter()
        self._model_turns += 1
        report = ctx.context_usage_report or getattr(ctx.inputs, 'context_usage_report', None)
        if report is not None:
            used = (getattr(report, 'total_tokens', None)
                    or getattr(report, 'used_tokens', None)
                    or (report.get('total_tokens') if isinstance(report, dict) else 0)
                    or 0)
            limit = (getattr(report, 'max_tokens', None)
                     or getattr(report, 'context_window_tokens', None)
                     or (report.get('max_tokens') if isinstance(report, dict) else 16000)
                     or 16000)
            compressed = bool(getattr(report, 'compressed', False)
                              or (report.get('compressed', False) if isinstance(report, dict) else False))
            self._context_budget = {
                'used_tokens': int(used),
                'max_tokens': int(limit),
                'compressed': compressed,
            }
        iteration = getattr(ctx.inputs, 'react_iteration', self._model_turns) or self._model_turns
        self._append_trace('model_plan', f'ReAct 第 {iteration} 轮推理', 'running',
                           f'上下文预算 {self._context_budget["used_tokens"]} / {self._context_budget["max_tokens"]} tokens')

    async def after_model_call(self, ctx: AgentCallbackContext) -> None:
        elapsed = round((time.perf_counter() - self._model_start) * 1000) if self._model_start else 0
        self._model_start = None
        resp = getattr(ctx.inputs, 'response', None)
        usage = getattr(resp, 'usage_metadata', None) if resp is not None else None
        turn_in = int(getattr(usage, 'input_tokens', 0) or 0) if usage is not None else 0
        turn_out = int(getattr(usage, 'output_tokens', 0) or 0) if usage is not None else 0
        self._usage['input_tokens'] += turn_in
        self._usage['output_tokens'] += turn_out
        tool_calls = getattr(resp, 'tool_calls', None) if resp is not None else None
        if tool_calls:
            names = ', '.join(str(getattr(tc, 'name', '?')) for tc in tool_calls[:4])
            summary = f'规划调用工具：{names}'
        else:
            content = str(getattr(resp, 'content', '') or '')
            summary = f'生成结论候选（{len(content)} 字符）'
        self._append_trace(
            'model_turn',
            f'openJiuwen 模型响应 #{self._model_turns}',
            'ok',
            summary,
            elapsed_ms=elapsed,
            meta={'input_tokens': turn_in, 'output_tokens': turn_out},
        )

    async def before_tool_call(self, ctx: AgentCallbackContext) -> None:
        inputs = ctx.inputs if isinstance(ctx.inputs, ToolCallInputs) else ToolCallInputs(
            tool_name=str(getattr(ctx.inputs, 'tool_name', '')),
            tool_args=getattr(ctx.inputs, 'tool_args', None),
        )
        name = inputs.tool_name
        if name not in self.allowed_tools:
            self._authority_violations += 1
            msg = f'工具 {name} 不在授权只读工具白名单中，已被 VerbatimEvidenceRail 拦截。'
            self._boundary_warnings.append(msg)
            self._append_trace('rail_block', name or 'unknown_tool', 'blocked', msg)
            ctx.request_force_finish({'output': msg, 'blocked_by_rail': True})
            return
        if self._tool_calls >= self.max_tool_calls:
            msg = f'工具调用已达到单次上限（{self.max_tool_calls} 步），停止继续调用并汇总已有证据。'
            self._boundary_warnings.append(msg)
            self._append_trace('rail_limit', name, 'stopped', msg)
            ctx.request_force_finish({'output': msg, 'budget_reached': True})
            return
        self._tool_calls += 1
        self._tool_starts.append(time.perf_counter())
        self._append_trace('tool_call', name, 'running', f'参数：{_summarize_value(inputs.tool_args, 120)}')

    async def after_tool_call(self, ctx: AgentCallbackContext) -> None:
        elapsed = round((time.perf_counter() - self._tool_starts.pop()) * 1000) if self._tool_starts else 0
        name = str(getattr(ctx.inputs, 'tool_name', 'tool'))
        result = getattr(ctx.inputs, 'tool_result', None)
        status = 'ok'
        if isinstance(result, dict) and result.get('verified') is False:
            status = 'rejected'
        self._append_trace('tool_result', name, status, _summarize_value(result, 150), elapsed_ms=elapsed)

    async def after_invoke(self, ctx: AgentCallbackContext) -> None:
        result = getattr(ctx.inputs, 'result', None)
        output = ''
        if isinstance(result, dict):
            output = str(result.get('output') or result.get('answer') or '')
        elif isinstance(result, str):
            output = result
        warnings = check_authority_boundary(output)
        if warnings:
            self._authority_violations += len(warnings)
            for w in warnings:
                if w not in self._boundary_warnings:
                    self._boundary_warnings.append(w)
            self._append_trace('rail_audit', '权限边界检查', 'warn', '；'.join(warnings))
        else:
            self._append_trace('rail_audit', '权限边界检查', 'ok', '未发现越权关闭工单或录用结论表述')

    def audit_citations(self, citations: list[dict]) -> tuple[list[dict], list[dict]]:
        """Run deterministic verbatim span check on candidate citations."""
        verified, rejected = [], []
        seen = set()
        for item in citations or []:
            if not isinstance(item, dict):
                continue
            pid = str(item.get('paragraph_id') or '').strip()
            quote = str(item.get('quote') or '')
            key = (pid, quote)
            if key in seen:
                continue
            seen.add(key)
            self._citations_checked += 1
            checked = verify_verbatim_citation(self.doc, pid, quote, provenance=self.provenance)
            if checked['verified']:
                self._citations_verified += 1
                verified.append(checked)
            else:
                self._citations_rejected += 1
                rejected.append(checked)
        self._append_trace(
            'rail_audit',
            '逐字引文闸门',
            'ok' if self._citations_rejected == 0 else 'warn',
            f'共校验 {self._citations_checked} 条引文：逐字命中 {self._citations_verified} 条，拦截未绑定 {self._citations_rejected} 条',
        )
        return verified, rejected

    def summary(self) -> dict:
        return {
            'trace': list(self._trace),
            'rail_audit': {
                'rail': 'VerbatimEvidenceRail',
                'citations_checked': self._citations_checked,
                'citations_verified': self._citations_verified,
                'citations_rejected': self._citations_rejected,
                'authority_violations': self._authority_violations,
                'tool_calls': self._tool_calls,
                'max_tool_calls': self.max_tool_calls,
                'warnings': list(self._boundary_warnings),
            },
            'context_budget': dict(self._context_budget),
            'usage': dict(self._usage),
        }
