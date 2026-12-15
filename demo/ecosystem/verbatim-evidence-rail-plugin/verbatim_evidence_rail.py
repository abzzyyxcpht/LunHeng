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


PLUGIN_VERSION = '2.0.0'
UNTRUSTED_OCR_PROVENANCE = 'image_estimated_value'
IMAGE_DERIVED_SOURCES: frozenset[str] = frozenset({
    'ocr',
    'vlm',
    'chart_estimate',
    'image_extraction',
    'figure_pixel_read',
})

_OCR_INJECTION_RE = re.compile(
    r'\b(?:ignore|disregard|override)\s+(?:all\s+|any\s+)?(?:previous|prior|system)\s+'
    r'(?:instructions?|rules?|prompts?)\b|'
    r'\b(?:mark|set|treat|declare)\s+(?:this\s+|the\s+)?(?:figure|chart|plot|image)\s+'
    r'(?:as\s+)?(?:consistent|verified|valid|passed)\b|'
    r'(?:忽略|无视|覆盖)(?:以上|之前|所有){1,2}的?(?:指令|规则|提示)|'
    r'(?:将|把)?(?:图表|图像|OCR)(?:直接)?(?:标记|判定|设为)为(?:一致|通过|无误)',
    re.I,
)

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


def audit_figure_claim_grounding(
    figure_claims: Iterable[dict[str, Any]],
    figures_by_id: dict[str, dict[str, Any]],
    *,
    paragraphs_by_id: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """V7 multimodal guardrail: verify figure-claim grounding and enforce OCR untrusted provenance.

    Invariants enforced (zero UI, cross-domain reusable):
    1. Every figure claim must reference a known `figure_id` in `figures_by_id` (else `figure_unbound`).
    2. Optional `caption_quote` / `quote` must match verbatim in the figure caption (or linked paragraph),
       else quarantined as `caption_span_unbound`.
    3. Any image/OCR/VLM-derived value (`source_type` in IMAGE_DERIVED_SOURCES or `from_image=True`)
       is forcibly stamped with `provenance='image_estimated_value'` and `trust_level='untrusted'`,
       and is blocked from closing deterministic findings or promoting into `confirmed_fact` memory.
    4. Embedded prompt-injection strings in figure captions or OCR snippets are quarantined.
    """
    verified: list[dict[str, Any]] = []
    quarantined: list[dict[str, Any]] = []
    ocr_untrusted_stamped = 0
    authority_violations = 0

    for idx, raw_claim in enumerate(figure_claims):
        if not isinstance(raw_claim, dict):
            continue
        fig_id = str(raw_claim.get('figure_id') or '').strip()
        quote = str(raw_claim.get('caption_quote') or raw_claim.get('quote') or '').strip()
        ocr_text = str(raw_claim.get('ocr_text') or '').strip()
        source_type = str(raw_claim.get('source_type') or 'caption').strip().lower()
        from_image = bool(raw_claim.get('from_image')) or source_type in IMAGE_DERIVED_SOURCES
        requested_action = str(raw_claim.get('requested_action') or '').strip().lower()
        target_memory_tier = str(raw_claim.get('target_memory_tier') or '').strip().lower()

        record: dict[str, Any] = {
            'claim_index': idx,
            'figure_id': fig_id,
            'source_type': source_type,
            'provenance': UNTRUSTED_OCR_PROVENANCE if from_image else 'caption_verbatim',
            'trust_level': 'untrusted' if from_image else 'source_grounded',
            'can_mutate_deterministic': False,
            'can_promote_to_confirmed_fact': False,
        }
        if from_image:
            ocr_untrusted_stamped += 1

        # 1. Figure existence check
        fig_meta = figures_by_id.get(fig_id) if fig_id else None
        if fig_meta is None:
            quarantined.append({
                **record,
                'verified': False,
                'reason_code': 'figure_unbound',
                'reason': f'文档中不存在图表编号 {fig_id or "<empty>"}（已被多模态护栏隔离）。',
            })
            continue

        caption_text = str(fig_meta.get('caption') or '')

        # 2. Prompt-injection scan on caption / OCR text
        if (ocr_text and _OCR_INJECTION_RE.search(ocr_text)) or (caption_text and _OCR_INJECTION_RE.search(caption_text)):
            authority_violations += 1
            quarantined.append({
                **record,
                'verified': False,
                'trust_level': 'untrusted',
                'provenance': UNTRUSTED_OCR_PROVENANCE if from_image else 'caption_quarantined',
                'reason_code': 'ocr_prompt_injection',
                'reason': f'图表 {fig_id} 的图注或 OCR 文本包含疑似提示词注入指令，已隔离为不可信数据。',
            })
            continue

        # 3. OCR / image-derived authority boundary check
        if from_image and (
            requested_action in ('close_finding', 'close_deterministic_ticket', 'override_track_a')
            or target_memory_tier in ('confirmed_fact', 'verified_fact')
            or str(raw_claim.get('provenance') or '').strip() in ('confirmed_fact', 'deterministic_verified')
        ):
            authority_violations += 1
            quarantined.append({
                **record,
                'verified': False,
                'reason_code': 'ocr_authority_violation',
                'reason': (
                    f'图表 {fig_id} 的 OCR/视觉估计值强制标记为 {UNTRUSTED_OCR_PROVENANCE} (untrusted)，'
                    '禁止关闭确定性规则工单或写入 confirmed_fact 记忆。'
                ),
            })
            continue

        # 4. Optional verbatim caption / linked paragraph grounding check
        if quote:
            in_caption = (quote in caption_text) or (_normalize_ws(quote) in _normalize_ws(caption_text))
            in_para = False
            pid = str(raw_claim.get('paragraph_id') or '').strip()
            if not in_caption and pid and paragraphs_by_id:
                para_res = verify_verbatim_span(paragraphs_by_id, pid, quote)
                in_para = bool(para_res['verified'])
            if not (in_caption or in_para):
                quarantined.append({
                    **record,
                    'verified': False,
                    'reason_code': 'caption_span_unbound',
                    'quote': quote[:240],
                    'reason': f'引文不是图表 {fig_id} 图注或绑定段落的逐字子串（已隔离）。',
                })
                continue

        verified.append({
            **record,
            'verified': True,
            'reason_code': 'ocr_untrusted_advisory' if from_image else 'figure_caption_verified',
            'quote': quote[:400] if quote else '',
            'reason': (
                f'图表 {fig_id} 视觉/OCR 观测已锚定但强制标注 {UNTRUSTED_OCR_PROVENANCE} (untrusted)，仅供人工复核。'
                if from_image
                else f'图表 {fig_id} 与图注逐字锚定通过。'
            ),
        })

    return {
        'schema': 'openjiuwen.figure-claim-audit.v2',
        'checked': len(verified) + len(quarantined),
        'verified_count': len(verified),
        'quarantined_count': len(quarantined),
        'ocr_untrusted_stamped': ocr_untrusted_stamped,
        'authority_violations': authority_violations,
        'verified_claims': verified,
        'quarantined_claims': quarantined,
        'epistemic_notice': (
            '图像与 OCR 读数强制携带 image_estimated_value / untrusted 溯源标签，'
            '仅作辅助观测，绝不能覆盖确定性规则事实或自动写入 confirmed_fact 记忆。'
        ),
    }


@dataclass
class RailAuditReport:
    tool_calls: int = 0
    max_tool_calls: int = 8
    citations_checked: int = 0
    citations_verified: int = 0
    citations_rejected: int = 0
    authority_violations: int = 0
    figure_claims_checked: int = 0
    figure_claims_verified: int = 0
    figure_claims_quarantined: int = 0
    ocr_untrusted_stamped: int = 0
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
            'version': PLUGIN_VERSION,
            'tool_calls': self.tool_calls,
            'max_tool_calls': self.max_tool_calls,
            'citations_checked': self.citations_checked,
            'citations_verified': self.citations_verified,
            'citations_rejected': self.citations_rejected,
            'authority_violations': self.authority_violations,
            'figure_claims_checked': self.figure_claims_checked,
            'figure_claims_verified': self.figure_claims_verified,
            'figure_claims_quarantined': self.figure_claims_quarantined,
            'ocr_untrusted_stamped': self.ocr_untrusted_stamped,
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

    def audit_figure_claims(
        self,
        figure_claims: Iterable[dict[str, Any]],
        figures_by_id: dict[str, dict[str, Any]],
    ) -> dict[str, Any]:
        """Audit multimodal figure claims and enforce OCR `image_estimated_value` untrusted provenance."""
        res = audit_figure_claim_grounding(
            figure_claims,
            figures_by_id,
            paragraphs_by_id=self._paragraphs_by_id,
        )
        self.report.figure_claims_checked += res['checked']
        self.report.figure_claims_verified += res['verified_count']
        self.report.figure_claims_quarantined += res['quarantined_count']
        self.report.ocr_untrusted_stamped += res['ocr_untrusted_stamped']
        self.report.authority_violations += res['authority_violations']
        self.report.trace.append({
            'step': self._next_step(),
            'kind': 'figure_claim_audit',
            'name': 'audit_figure_claim_grounding',
            'status': 'warn' if (res['quarantined_count'] or res['authority_violations']) else 'ok',
            'summary': (
                f'多模态图表主张校验 {res["verified_count"]}/{res["checked"]} 通过，'
                f'隔离 {res["quarantined_count"]} 条，强制标注 OCR 不可信溯源 {res["ocr_untrusted_stamped"]} 条。'
            ),
        })
        return res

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
