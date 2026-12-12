# Copyright (c) 2026 LunHeng Team. Apache-2.0.
"""Standalone openJiuwen AgentRail Plugin: VerbatimEvidenceRail.

Zero UI dependencies. Drop-in guardrail for any openJiuwen ReActAgent or
ReActAgentEvolve workflow that must ground every citation in exact source text
(academic peer review, legal contract audit, financial filing QA, clinical audit).
"""
from __future__ import annotations

from dataclasses import dataclass, field
import json
import re
import time
from typing import Any, Iterable

try:
    from openjiuwen.core.single_agent.rail.base import AgentCallbackContext, AgentRail
except ImportError:  # pragma: no cover - allows static inspection without SDK
    AgentCallbackContext = Any  # type: ignore

    class AgentRail:  # type: ignore
        priority: int = 50


DEFAULT_FORBIDDEN_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ('unauthorized_closure', re.compile(r'(已自动关闭工单|已自动结案|已替您批准|已强制通过|automatically\s+closed\s+ticket)', re.I)),
    ('unauthorized_verdict', re.compile(r'(保证录用|必定录用|建议直接拒稿|必被拒稿|guarantee\s+acceptance|must\s+be\s+rejected)', re.I)),
    ('unverified_misconduct', re.compile(r'(构成学术不端|存在数据造假|学术造假行为|scientific\s+misconduct|data\s+fabrication)', re.I)),
)


def _normalize_ws(text: str) -> str:
    return re.sub(r'\s+', ' ', str(text or '').strip())


def verify_verbatim_span(
    paragraphs_by_id: dict[str, dict[str, Any]],
    paragraph_id: str,
    quote: str,
) -> dict[str, Any]:
    """Verify that `quote` is a literal verbatim substring of `paragraph_id`."""
    pid = str(paragraph_id or '').strip()
    raw_quote = str(quote or '').strip()
    if not pid or not raw_quote:
        return {
            'verified': False,
            'reason_code': 'span_unbound',
            'paragraph_id': pid,
            'quote': raw_quote[:240],
            'reason': '缺少段落编号或逐字引文内容。',
        }
    target = paragraphs_by_id.get(pid)
    if target is None:
        return {
            'verified': False,
            'reason_code': 'span_unbound',
            'paragraph_id': pid,
            'quote': raw_quote[:240],
            'reason': f'文档中不存在段落编号 {pid}。',
        }
    source_text = str(target.get('text') or '')
    matched = (raw_quote in source_text) or (_normalize_ws(raw_quote) in _normalize_ws(source_text))
    if not matched:
        return {
            'verified': False,
            'reason_code': 'span_unbound',
            'paragraph_id': pid,
            'quote': raw_quote[:240],
            'reason': f'引文不是段落 {pid} 的逐字子串（已被逐字护栏隔离）。',
        }
    result: dict[str, Any] = {
        'verified': True,
        'reason_code': 'verbatim_verified',
        'paragraph_id': pid,
        'quote': raw_quote[:400],
    }
    for meta_key in ('source_path', 'source_lines', 'page', 'section'):
        if target.get(meta_key) is not None:
            result[meta_key] = target[meta_key]
    return result


@dataclass
class RailAuditReport:
    tool_calls: int = 0
    max_tool_calls: int = 8
    citations_checked: int = 0
    citations_verified: int = 0
    citations_rejected: int = 0
    authority_violations: int = 0
    context_tokens: int = 0
    context_max_tokens: int = 16000
    context_compressed: bool = False
    warnings: list[str] = field(default_factory=list)
    trace: list[dict[str, Any]] = field(default_factory=list)
    verified_citations: list[dict[str, Any]] = field(default_factory=list)
    rejected_citations: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            'rail': 'VerbatimEvidenceRail',
            'tool_calls': self.tool_calls,
            'max_tool_calls': self.max_tool_calls,
            'citations_checked': self.citations_checked,
            'citations_verified': self.citations_verified,
            'citations_rejected': self.citations_rejected,
            'authority_violations': self.authority_violations,
            'context_budget': {
                'used_tokens': self.context_tokens,
                'max_tokens': self.context_max_tokens,
                'compressed': self.context_compressed,
            },
            'warnings': list(self.warnings),
            'trace': list(self.trace),
            'verified_citations': list(self.verified_citations),
            'rejected_citations': list(self.rejected_citations),
        }


class VerbatimEvidenceRail(AgentRail):
    """Framework-native openJiuwen AgentRail enforcing verbatim grounding & tool governance.

    Hooks real openJiuwen lifecycle callbacks:
      - `before_tool_call`: allowlist & max tool-call budget enforcement.
      - `after_tool_call`: secret redaction + elapsed telemetry.
      - `before_model_call` / `after_model_call`: verbatim citation verification,
        `span_unbound` quarantine, and domain authority boundary checks.
      - `after_invoke`: ContextEngine budget summary capture.
    """

    priority = 20

    def __init__(
        self,
        paragraphs: Iterable[dict[str, Any]],
        *,
        allowed_tools: set[str] | None = None,
        max_tool_calls: int = 8,
        forbidden_patterns: tuple[tuple[str, re.Pattern[str]], ...] = DEFAULT_FORBIDDEN_PATTERNS,
        secret_to_redact: str | None = None,
        context_max_tokens: int = 16000,
    ):
        super().__init__()
        self._paragraphs_by_id: dict[str, dict[str, Any]] = {
            str(p['id']): dict(p) for p in paragraphs if isinstance(p, dict) and p.get('id')
        }
        self.allowed_tools = set(allowed_tools) if allowed_tools is not None else None
        self.max_tool_calls = max(1, int(max_tool_calls))
        self.forbidden_patterns = forbidden_patterns
        self._secret = secret_to_redact if isinstance(secret_to_redact, str) and secret_to_redact else None
        self.report = RailAuditReport(
            max_tool_calls=self.max_tool_calls,
            context_max_tokens=int(context_max_tokens),
        )
        self._tool_starts: dict[str, float] = {}
        self._model_starts: list[float] = []
        self._step_counter = 0

    def _next_step(self) -> int:
        self._step_counter += 1
        return self._step_counter

    def _redact(self, text: str) -> str:
        if self._secret and self._secret in text:
            return text.replace(self._secret, '[REDACTED]')
        return text

    async def before_tool_call(self, ctx: AgentCallbackContext) -> None:
        inputs = getattr(ctx, 'inputs', None)
        tool_name = str(getattr(inputs, 'tool_name', '') or '')
        if self.allowed_tools is not None and tool_name not in self.allowed_tools:
            self.report.authority_violations += 1
            msg = f'工具 {tool_name} 不在允许白名单内，已被 VerbatimEvidenceRail 拦截。'
            self.report.warnings.append(msg)
            self.report.trace.append({
                'step': self._next_step(), 'kind': 'rail_block', 'name': tool_name,
                'status': 'blocked', 'summary': msg,
            })
            raise PermissionError(msg)
        if self.report.tool_calls >= self.max_tool_calls:
            msg = f'工具调用次数已达上限（{self.max_tool_calls}），护栏已终止额外调用。'
            self.report.warnings.append(msg)
            self.report.trace.append({
                'step': self._next_step(), 'kind': 'rail_block', 'name': tool_name,
                'status': 'budget_capped', 'summary': msg,
            })
            raise RuntimeError(msg)
        self.report.tool_calls += 1
        call_id = str(getattr(inputs, 'tool_call_id', '') or f'call-{self.report.tool_calls}')
        self._tool_starts[call_id] = time.perf_counter()

    async def after_tool_call(self, ctx: AgentCallbackContext) -> None:
        inputs = getattr(ctx, 'inputs', None)
        tool_name = str(getattr(inputs, 'tool_name', '') or '')
        call_id = str(getattr(inputs, 'tool_call_id', '') or '')
        started = self._tool_starts.pop(call_id, None)
        elapsed_ms = round((time.perf_counter() - started) * 1000) if started else 0
        raw_res = getattr(inputs, 'tool_result', None)
        if isinstance(raw_res, str):
            redacted = self._redact(raw_res)
            if redacted != raw_res:
                try:
                    inputs.tool_result = redacted
                except Exception:
                    pass
            summary = redacted[:180]
        else:
            summary = self._redact(json.dumps(raw_res, ensure_ascii=False, default=str))[:180]
        self.report.trace.append({
            'step': self._next_step(), 'kind': 'tool_call', 'name': tool_name,
            'status': 'ok', 'elapsed_ms': elapsed_ms, 'summary': summary,
        })

    async def before_model_call(self, ctx: AgentCallbackContext) -> None:
        self._model_starts.append(time.perf_counter())

    async def after_model_call(self, ctx: AgentCallbackContext) -> None:
        started = self._model_starts.pop() if self._model_starts else None
        elapsed_ms = round((time.perf_counter() - started) * 1000) if started else 0
        inputs = getattr(ctx, 'inputs', None)
        response = getattr(inputs, 'model_response', None)
        content = getattr(response, 'content', '') if response is not None else ''
        if isinstance(content, str) and content.strip():
            cleaned = self._redact(content)
            for tag, pattern in self.forbidden_patterns:
                if pattern.search(cleaned):
                    self.report.authority_violations += 1
                    warn = f'模型输出触发权限边界规则（{tag}），已标记拦截并提示人工复核。'
                    self.report.warnings.append(warn)
                    cleaned = pattern.sub('[护栏拦截：越权表述]', cleaned)
            try:
                response.content = cleaned
            except Exception:
                pass
            self.audit_structured_payload(cleaned)
        self.report.trace.append({
            'step': self._next_step(), 'kind': 'model_call', 'name': 'openjiuwen.llm',
            'status': 'ok', 'elapsed_ms': elapsed_ms,
            'summary': f'本轮模型响应已通过护栏审计（累计校验引文 {self.report.citations_checked} 条）。',
        })

    def audit_structured_payload(self, text: str) -> dict[str, Any] | None:
        """Extract JSON object from text and verify every citation against verbatim paragraphs."""
        if not isinstance(text, str) or '{' not in text:
            return None
        candidate = text.strip()
        fence = re.search(r'```(?:json)?\s*\n?(\{.*?\})\s*\n?```', candidate, flags=re.S | re.I)
        if fence:
            candidate = fence.group(1).strip()
        else:
            s, e = candidate.find('{'), candidate.rfind('}')
            if e > s:
                candidate = candidate[s:e + 1]
        try:
            data = json.loads(candidate)
        except ValueError:
            return None
        if not isinstance(data, dict):
            return None
        for item in data.get('citations') or []:
            if not isinstance(item, dict):
                continue
            self.report.citations_checked += 1
            res = verify_verbatim_span(
                self._paragraphs_by_id,
                str(item.get('paragraph_id') or ''),
                str(item.get('quote') or ''),
            )
            if res['verified']:
                self.report.citations_verified += 1
                self.report.verified_citations.append(res)
            else:
                self.report.citations_rejected += 1
                self.report.rejected_citations.append(res)
        return data

    async def after_invoke(self, ctx: AgentCallbackContext) -> None:
        context_engine = getattr(ctx, 'context_engine', None)
        if context_engine is not None:
            for attr in ('token_count', 'used_tokens', 'current_tokens'):
                val = getattr(context_engine, attr, None)
                if isinstance(val, int) and val >= 0:
                    self.report.context_tokens = val
                    break
        self.report.trace.append({
            'step': self._next_step(), 'kind': 'rail_audit', 'name': 'VerbatimEvidenceRail',
            'status': 'warn' if (self.report.citations_rejected or self.report.authority_violations) else 'ok',
            'summary': (
                f'逐字引文命中 {self.report.citations_verified}/{self.report.citations_checked}，'
                f'拦截未绑定 {self.report.citations_rejected}，权限越界 {self.report.authority_violations}。'
            ),
        })
