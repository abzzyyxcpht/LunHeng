# Copyright (c) 2026 LunHeng. Apache-2.0.
"""V6 Declarative Tool Capability Registry, Goal-Driven Selection & DAG Validator.

Extends the V5 `task_planner.TOOL_CATALOG` (8 real local tools) with 4 V6 capabilities
(`evidence_intelligence`, `evidence_invalidation`, `venue_gap_analysis`, and
`human_confirmation_gate`) into a 12-tool capability manifest with explicit JSON
Schemas, preconditions, side-effect contracts, retry policies, permission levels,
openJiuwen compatibility flags, and MCP mapping metadata.

Provides:
  - `ToolCapability` dataclass with strict contract validation.
  - `ToolCapabilityRegistry` with:
      * `select_tools_for_goal(goal, context)` — capability-driven selection over
        semantic `task_types` and live document `preconditions`.
      * `validate_dag(steps)` — Kahn's algorithm cycle detection, missing dependency
        detection, duplicate node detection, and parallel layer decomposition.
      * `export_manifest()` — serializable catalog for HTTP APIs and Control Center UI.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import re
from typing import Any

try:
    from prototype.mcp_service import DOCUMENT_SCHEMA
except ImportError:
    # Minimal portable Windows desktop runtime does not bundle optional fastmcp.
    DOCUMENT_SCHEMA = {
        'type': 'object',
        'properties': {
            'manuscript': {'type': 'object'},
            'experiment': {'type': 'object'},
            'references': {'type': 'array'},
        },
        'required': ['manuscript'],
    }
from prototype.task_planner import TOOL_CATALOG as V5_TOOL_CATALOG
from prototype.task_planner import analyze_document_profile

SCHEMA = 'lunheng.tool-registry.v6'
SCHEMA_V7 = 'lunheng.tool-registry.v7'

V6_TOOL_NAMES: tuple[str, ...] = (
    'deterministic_audit',
    'computed_facts',
    'qualifier_disambiguation',
    'citation_metadata_audit',
    'submission_readiness',
    'consistency_impact',
    'evidence_intelligence',
    'evidence_invalidation',
    'venue_gap_analysis',
    'rebuttal_preview',
    'react_deep_investigation',
    'human_confirmation_gate',
)

V7_TOOL_NAMES: tuple[str, ...] = (
    'claim_strength_audit',
    'rebuttal_verification',
    'multimodal_figure_audit',
    'cross_paper_verification',
)

VALID_TRACKS = ('A_deterministic', 'B_agent', 'human_gate')
VALID_SIDE_EFFECTS = ('none', 'local_state_write', 'external_read', 'author_decision_required')
VALID_PERMISSION_LEVELS = (
    'read_only',
    'local_audit',
    'external_consent_required',
    'human_approval_required',
)

REGISTRY_EPISTEMIC_NOTICE = (
    '注册表严格区分轨道 A 本地确定性工具（0 模型调用、0 外网请求）、'
    '轨道 B 显式授权 Agent 调查与人工审批关口（human_gate）；'
    '所有工具均不得自动关闭确定性规则工单，亦不预测期刊录用结果。'
)

# Reusable compact JSON Schema fragments for tool IO contracts.
_STEP_OUTPUT_SCHEMA: dict[str, Any] = {
    'type': 'object',
    'required': ['findings_count', 'anchors', 'summary', 'details'],
    'properties': {
        'findings_count': {'type': 'integer', 'minimum': 0},
        'anchors': {'type': 'array', 'items': {'type': 'object'}},
        'summary': {'type': 'string'},
        'details': {'type': 'object'},
    },
}

_DOC_AND_REVIEW_INPUT_SCHEMA: dict[str, Any] = {
    'type': 'object',
    'required': ['document'],
    'properties': {
        'document': DOCUMENT_SCHEMA,
        'review': {'type': 'object', 'description': '可选：上游 deterministic_audit 产生的规则审计对象。'},
    },
}

# Declarative bilingual capability signal map: semantic task_type -> regex pattern.
CAPABILITY_SIGNAL_MAP: dict[str, re.Pattern[str]] = {
    'audit': re.compile(
        r'(预审|审计|全面|全量|全稿|基础检查|规则检查|核查|体检|'
        r'\b(?:audit|review|baseline|comprehensive|full\s+check|inspect\w*)\b)',
        re.I,
    ),
    'statistics': re.compile(
        r'(统计|样本量?|复算|复现|可复现|混淆矩阵|泄漏|准确率|数据划分|有理数|csv|'
        r'\b(?:stat(?:istic)?s?|sample(?:\s+size)?|reproducib\w*|computed\s+facts?|'
        r'confusion|leakage|accuracy|csv|split)\b)',
        re.I,
    ),
    'disambiguation': re.compile(
        r'(限定词|消歧|误报|子集|大测试集|小测试集|口径|'
        r'\b(?:qualifier|disambiguat\w*|false\s+positive|subset|large\s*/\s*small)\b)',
        re.I,
    ),
    'citations': re.compile(
        r'(文献|引文|参考文献|doi|arxiv|crossref|ssrf|元数据|书目|'
        r'\b(?:citation|reference|bibliograph\w*|metadata|doi|arxiv)\b)',
        re.I,
    ),
    'readiness': re.compile(
        r'(投稿|体检|12\s*维|十二维|全维度|就绪|自查|清单|准备|终审|出稿|全面检查|'
        r'\b(?:submi\w*|readiness|checklist|pre[- ]?submission|12[- ]?dim\w*)\b)',
        re.I,
    ),
    'consistency': re.compile(
        r'(一致性|影响网络|传播|关联图|图谱|跨表|跨文件|连锁|波及|冲突网络|图表|方法|结果|结论|'
        r'\b(?:consistency|impact(?:\s+network)?|propagat\w*|cross[- ]?(?:table|file)|'
        r'conflict\s+graph|figure|table|method|result|conclusion)\b)',
        re.I,
    ),
    'evidence_intel': re.compile(
        r'(证据智能|证据链|证据充分|充分性|锚点溯源|证据质量|证据评估|'
        r'\b(?:evidence\s+intel(?:ligence)?|evidence\s+chain|sufficiency|provenance\s+audit)\b)',
        re.I,
    ),
    'invalidation': re.compile(
        r'(失效|过时|变更影响|修订追踪|修订失效|基线指纹|指纹比对|依赖失效|跨版本|版本对比|修订对比|'
        r'\b(?:invalidat\w*|stale(?:ness)?|fingerprint|delta\s+check|revision\s+impact|cross[- ]?version)\b)',
        re.I,
    ),
    'venue_gap': re.compile(
        r'(期刊|顶会|会议|规范差距|刊物差距|目标刊物|投稿差距|acl|emnlp|naacl|neurips|icml|iclr|cvpr|nature|science|ieee|'
        r'\b(?:venue(?:\s+gap)?|journal\s+gap|conference\s+requirement|target\s+venue)\b)',
        re.I,
    ),
    'rebuttal': re.compile(
        r'(回复信|审稿回复|返修|逐点回复|补证信|审稿意见|'
        r'\b(?:rebuttal|response\s+letter|reviewer\s+response|point[- ]by[- ]point)\b)',
        re.I,
    ),
    'claim_strength': re.compile(
        r'(主张强度|主张核查|因果主张|因果宣称|过度推断|过度外推|无证据|证据不足|结论强度|结论核查|主张|'
        r'\b(?:claim\s*strength|claims?|conclusions?|causal\s*(?:claim|overclaim)|overclaim|unsupported\s+claim)\b)',
        re.I,
    ),
    'causal_overclaim': re.compile(
        r'(因果(?:宣称|主张|外推|推断|越界)|无实验支撑|'
        r'\b(?:causal(?:ly)?|causal\s+overclaim|unsubstantiated\s+causal)\b)',
        re.I,
    ),
    'evidence_gap': re.compile(
        r'(证据缺口|缺少实验|缺乏证据|补证需求|'
        r'\b(?:evidence\s+gap|missing\s+evidence|unbacked\s+claim)\b)',
        re.I,
    ),
    'insufficient_evidence': re.compile(
        r'(证据不足|暂不能确认|待补证|'
        r'\b(?:insufficient\s+evidence|cannot\s+confirm|unverified\s+claim)\b)',
        re.I,
    ),
    'revision_verification': re.compile(
        r'(核对回复|验证回复|回复信核验|改稿落实|修改落实|核对修改|回复一致性|'
        r'\b(?:verify\s+rebuttal|rebuttal\s*(?:check|verif\w*|consistency|mismatch)|revision\s+verif\w*)\b)',
        re.I,
    ),
    'table_cell_check': re.compile(
        r'(单元格核对|表格落实|表\s*\d+\s*(?:更新|修改|数值)|'
        r'\b(?:table\s+cell|cell\s+check|table\s*\d+\s*updat\w*)\b)',
        re.I,
    ),
    'multimodal_figure': re.compile(
        r'(多模态|配图|图件数值|柱状图|折线图|散点图|图像核查|视觉一致性|'
        r'\b(?:multimodal|figure\s*(?:audit|ocr|chart|visual)|plot\s*check|visual\s+consistency)\b)',
        re.I,
    ),
    'figure_audit': re.compile(
        r'(图件核查|图表视觉|图像数据提取|\b(?:figure\s+audit|chart\s+audit)\b)',
        re.I,
    ),
    'visual_consistency': re.compile(
        r'(图文一致|视觉一致|\bvisual\s+consistency\b)',
        re.I,
    ),
    'cross_paper': re.compile(
        r'(跨论文|文献比对|前人结果|基线对照|引用核实|跨文献|'
        r'\b(?:cross[- ]?paper|prior\s*art|literature\s*verif\w*|baseline\s*paper)\b)',
        re.I,
    ),
    'citation_verification': re.compile(
        r'(跨论文引文核验|原文核对|引文内容核实|\b(?:citation\s+verification|cross[- ]?paper\s+citation)\b)',
        re.I,
    ),
    'prior_art_check': re.compile(
        r'(前人工作对照|已有基线核验|\b(?:prior\s*art\s*check|prior\s+baseline)\b)',
        re.I,
    ),
    'investigation': re.compile(
        r'(深度|深查|反证|调查|追查|react|ai\s*调查|调查员|修订建议|逐字补丁|'
        r'\b(?:deep|investigat\w*|counterevidence|counter[- ]?evidence|react\b|agent\s+investigat\w*)\b)',
        re.I,
    ),
    'human_checkpoint': re.compile(
        r'(人工确认|人工审批|作者审批|作者确认|审批关口|确认关口|人机协同|hitl|'
        r'\b(?:human\s*(?:approval|confirmation|checkpoint|gate|in\s+the\s+loop)|hitl|approve\s+gate)\b)',
        re.I,
    ),
}

_COMPREHENSIVE_GOAL_RE = re.compile(
    r'(全面|全量|全维度|综合|完整体检|端到端|\b(?:comprehensive|full\s+audit|end[- ]to[- ]end)\b)',
    re.I,
)


@dataclass(frozen=True)
class ToolCapability:
    """Declarative capability specification for an executable LunHeng V6 tool."""

    name: str
    title: str
    description: str
    track: str
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]
    preconditions: list[str]
    side_effects: str
    timeout_s: float
    idempotent: bool
    parallel_safe: bool
    retry_policy: dict[str, Any]
    permission_level: str
    task_types: tuple[str, ...]
    openjiuwen_compatible: bool
    mcp_mapped: bool
    order: int = 100
    produces: tuple[str, ...] = field(default_factory=tuple)
    depends_on_tools: tuple[str, ...] = field(default_factory=tuple)
    mcp_tool_names: tuple[str, ...] = field(default_factory=tuple)
    version_tier: str = 'v6'

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError('ToolCapability.name 不能为空。')
        if self.track not in VALID_TRACKS:
            raise ValueError(f'无效 track：{self.track}，必须为 {VALID_TRACKS} 之一。')
        if self.side_effects not in VALID_SIDE_EFFECTS:
            raise ValueError(f'无效 side_effects：{self.side_effects}，必须为 {VALID_SIDE_EFFECTS} 之一。')
        if self.permission_level not in VALID_PERMISSION_LEVELS:
            raise ValueError(
                f'无效 permission_level：{self.permission_level}，必须为 {VALID_PERMISSION_LEVELS} 之一。'
            )
        if not isinstance(self.timeout_s, (int, float)) or self.timeout_s <= 0:
            raise ValueError('ToolCapability.timeout_s 必须大于 0。')
        if not isinstance(self.input_schema, dict) or not isinstance(self.output_schema, dict):
            raise ValueError('input_schema 与 output_schema 必须为 JSON Schema 字典。')
        if not isinstance(self.retry_policy, dict):
            raise ValueError('retry_policy 必须为字典。')
        for req_key in ('max_retries', 'backoff_ms', 'retryable_errors'):
            if req_key not in self.retry_policy:
                raise ValueError(f'retry_policy 缺少必填键：{req_key}')
        if not isinstance(self.retry_policy['max_retries'], int) or self.retry_policy['max_retries'] < 0:
            raise ValueError('retry_policy.max_retries 必须为非负整数。')
        if not isinstance(self.retry_policy['backoff_ms'], int) or self.retry_policy['backoff_ms'] < 0:
            raise ValueError('retry_policy.backoff_ms 必须为非负整数。')
        if not isinstance(self.retry_policy['retryable_errors'], (list, tuple)):
            raise ValueError('retry_policy.retryable_errors 必须为列表或元组。')
        if not isinstance(self.preconditions, (list, tuple)):
            raise ValueError('preconditions 必须为字符串列表。')
        if not isinstance(self.task_types, tuple) or not self.task_types:
            raise ValueError('task_types 必须为非空字符串元组。')

    def to_dict(self) -> dict[str, Any]:
        return {
            'name': self.name,
            'title': self.title,
            'description': self.description,
            'track': self.track,
            'input_schema': self.input_schema,
            'output_schema': self.output_schema,
            'preconditions': list(self.preconditions),
            'produces': list(self.produces),
            'depends_on_tools': list(self.depends_on_tools),
            'side_effects': self.side_effects,
            'timeout_s': float(self.timeout_s),
            'idempotent': bool(self.idempotent),
            'parallel_safe': bool(self.parallel_safe),
            'retry_policy': {
                'max_retries': int(self.retry_policy['max_retries']),
                'backoff_ms': int(self.retry_policy['backoff_ms']),
                'retryable_errors': list(self.retry_policy['retryable_errors']),
            },
            'permission_level': self.permission_level,
            'task_types': list(self.task_types),
            'openjiuwen_compatible': bool(self.openjiuwen_compatible),
            'mcp_mapped': bool(self.mcp_mapped),
            'mcp_tool_names': list(self.mcp_tool_names),
            'order': int(self.order),
            'version_tier': self.version_tier,
        }


def _extract_context_state(context: dict[str, Any] | None) -> tuple[dict[str, Any], set[str], bool]:
    """Derive document profile and currently satisfied preconditions from caller context."""
    ctx = context if isinstance(context, dict) else {}
    document: dict[str, Any] | None = None
    if isinstance(ctx.get('document'), dict):
        document = ctx['document']
    elif 'manuscript' in ctx and isinstance(ctx.get('manuscript'), dict):
        document = ctx

    if isinstance(ctx.get('profile'), dict):
        profile = dict(ctx['profile'])
    elif document is not None:
        profile = analyze_document_profile(document)
    else:
        profile = {
            'title': '未命名稿件',
            'paragraph_count': 0,
            'table_count': 0,
            'has_tables': False,
            'test_row_count': 0,
            'train_id_count': 0,
            'has_reported_accuracy': False,
            'has_experiment': False,
            'reference_count': 0,
            'has_references': False,
            'source_file_count': 0,
            'source_files': [],
            'has_multi_file_source': False,
            'qualifier_cue_paragraphs': 0,
            'has_qualifier_signals': False,
            'numeric_cue_paragraphs': 0,
            'has_numeric_signals': False,
        }

    allow_model = bool(ctx.get('allow_model', False))
    satisfied: set[str] = set()
    if int(profile.get('paragraph_count') or 0) > 0:
        satisfied.add('has_manuscript')
    if bool(profile.get('has_experiment')) or int(profile.get('test_row_count') or 0) > 0:
        satisfied.add('has_experiment')
    if bool(profile.get('has_references')) or int(profile.get('reference_count') or 0) > 0:
        satisfied.add('has_citations')
    if bool(profile.get('has_tables')) or int(profile.get('table_count') or 0) > 0:
        satisfied.add('has_tables')
    if bool(ctx.get('has_review')) or isinstance(ctx.get('review'), dict):
        satisfied.add('has_review')
    if (
        isinstance(ctx.get('baseline_document'), dict)
        or isinstance(ctx.get('previous_document'), dict)
        or isinstance(ctx.get('baseline_review'), dict)
    ):
        satisfied.add('has_baseline')
    rebuttal_raw = ctx.get('rebuttal_text') if ctx.get('rebuttal_text') is not None else ctx.get('rebuttal')
    if (isinstance(rebuttal_raw, str) and rebuttal_raw.strip()) or isinstance(rebuttal_raw, (list, dict)) and bool(rebuttal_raw) or bool(ctx.get('reviewer_comments')):
        satisfied.add('has_rebuttal')
    if int(ctx.get('confirmed_findings') or 0) > 0:
        satisfied.add('has_confirmed_findings')
    # Offline fallback is always permitted when allow_model=False; when allow_model=True,
    # explicit author consent was already passed via allow_model=True.
    if not allow_model or ctx.get('allow_model') is True:
        satisfied.add('author_consent_if_model')
    return profile, satisfied, allow_model


def _infer_goal_task_types(goal: str, context: dict[str, Any] | None = None) -> list[str]:
    inferred: list[str] = []
    for task_type, pattern in CAPABILITY_SIGNAL_MAP.items():
        if pattern.search(goal):
            inferred.append(task_type)
    ctx = context if isinstance(context, dict) else {}
    if ctx.get('venue_target') and 'venue_gap' not in inferred:
        inferred.append('venue_gap')
    if (
        isinstance(ctx.get('baseline_document'), dict)
        or isinstance(ctx.get('previous_document'), dict)
        or isinstance(ctx.get('baseline_review'), dict)
    ) and 'invalidation' not in inferred:
        inferred.append('invalidation')
    rebuttal_raw = ctx.get('rebuttal_text') if ctx.get('rebuttal_text') is not None else ctx.get('rebuttal')
    has_rebuttal_ctx = (
        (isinstance(rebuttal_raw, str) and bool(rebuttal_raw.strip()))
        or (isinstance(rebuttal_raw, (list, dict)) and bool(rebuttal_raw))
        or bool(ctx.get('reviewer_comments'))
    )
    if has_rebuttal_ctx and 'revision_verification' not in inferred:
        inferred.append('revision_verification')
    return inferred


def _build_default_capabilities() -> list[ToolCapability]:
    """Construct the 12 canonical V6 capabilities, reusing V5 TOOL_CATALOG metadata."""

    def _v5_title(name: str, fallback: str) -> str:
        return str((V5_TOOL_CATALOG.get(name) or {}).get('title') or fallback)

    def _v5_desc(name: str, fallback: str) -> str:
        return str((V5_TOOL_CATALOG.get(name) or {}).get('summary_hint') or fallback)

    def _v5_order(name: str, fallback: int) -> int:
        return int((V5_TOOL_CATALOG.get(name) or {}).get('order') or fallback)

    default_retry = {
        'max_retries': 2,
        'backoff_ms': 50,
        'retryable_errors': ['RuntimeError', 'TimeoutError', 'OSError', 'ConnectionError'],
    }

    return [
        ToolCapability(
            name='deterministic_audit',
            title=_v5_title('deterministic_audit', '轨道 A 确定性规则全量预审'),
            description=_v5_desc('deterministic_audit', '执行 5 类本地确定性规则检查，建立可复算审计基线。'),
            track='A_deterministic',
            input_schema={
                'type': 'object',
                'required': ['document'],
                'properties': {'document': DOCUMENT_SCHEMA},
            },
            output_schema=_STEP_OUTPUT_SCHEMA,
            preconditions=['has_manuscript'],
            side_effects='none',
            timeout_s=15.0,
            idempotent=True,
            parallel_safe=True,
            retry_policy={
                'max_retries': 1,
                'backoff_ms': 50,
                'retryable_errors': ['RuntimeError', 'TimeoutError', 'OSError'],
            },
            permission_level='read_only',
            task_types=('audit',),
            openjiuwen_compatible=True,
            mcp_mapped=True,
            order=_v5_order('deterministic_audit', 10),
            produces=('has_review',),
            depends_on_tools=(),
            mcp_tool_names=(
                'lunheng_check_data_integrity',
                'lunheng_check_statistics',
                'lunheng_check_claim_scope',
                'lunheng_check_references',
                'lunheng_check_numeric_consistency',
            ),
        ),
        ToolCapability(
            name='computed_facts',
            title=_v5_title('computed_facts', '实验记录精确有理数复算'),
            description=_v5_desc('computed_facts', '对逐行测试记录与划分清单执行精确有理数复算并锚定 facts_hash。'),
            track='A_deterministic',
            input_schema={
                'type': 'object',
                'required': ['document'],
                'properties': {'document': DOCUMENT_SCHEMA},
            },
            output_schema=_STEP_OUTPUT_SCHEMA,
            preconditions=['has_manuscript', 'has_experiment'],
            side_effects='none',
            timeout_s=10.0,
            idempotent=True,
            parallel_safe=True,
            retry_policy=dict(default_retry),
            permission_level='read_only',
            task_types=('statistics',),
            openjiuwen_compatible=True,
            mcp_mapped=True,
            order=_v5_order('computed_facts', 20),
            produces=('has_computed_facts',),
            depends_on_tools=('deterministic_audit',),
            mcp_tool_names=('lunheng_compute_facts',),
        ),
        ToolCapability(
            name='qualifier_disambiguation',
            title=_v5_title('qualifier_disambiguation', '子集限定词口径消歧核查'),
            description=_v5_desc('qualifier_disambiguation', '识别 large/small、full/subset 等成对子集限定词以防误报。'),
            track='A_deterministic',
            input_schema=_DOC_AND_REVIEW_INPUT_SCHEMA,
            output_schema=_STEP_OUTPUT_SCHEMA,
            preconditions=['has_manuscript', 'has_review'],
            side_effects='none',
            timeout_s=10.0,
            idempotent=True,
            parallel_safe=True,
            retry_policy=dict(default_retry),
            permission_level='read_only',
            task_types=('statistics', 'disambiguation', 'consistency'),
            openjiuwen_compatible=True,
            mcp_mapped=False,
            order=_v5_order('qualifier_disambiguation', 30),
            depends_on_tools=('deterministic_audit', 'computed_facts'),
        ),
        ToolCapability(
            name='citation_metadata_audit',
            title=_v5_title('citation_metadata_audit', '引文元数据离线格式与抗 SSRF 核查'),
            description=_v5_desc('citation_metadata_audit', '对参考文献 DOI/arXiv 执行防 SSRF 规范化与本地缓存核对（0 外网请求）。'),
            track='A_deterministic',
            input_schema={
                'type': 'object',
                'required': ['document'],
                'properties': {'document': DOCUMENT_SCHEMA},
            },
            output_schema=_STEP_OUTPUT_SCHEMA,
            preconditions=['has_manuscript', 'has_citations'],
            side_effects='none',
            timeout_s=10.0,
            idempotent=True,
            parallel_safe=True,
            retry_policy=dict(default_retry),
            permission_level='read_only',
            task_types=('citations',),
            openjiuwen_compatible=True,
            mcp_mapped=True,
            order=_v5_order('citation_metadata_audit', 40),
            depends_on_tools=('deterministic_audit',),
            mcp_tool_names=('lunheng_check_references',),
        ),
        ToolCapability(
            name='submission_readiness',
            title=_v5_title('submission_readiness', '投稿前 12 维就绪度体检'),
            description=_v5_desc('submission_readiness', '输出带分母口径与逐字锚点的 12 维投稿前体检清单（不预测录用）。'),
            track='A_deterministic',
            input_schema=_DOC_AND_REVIEW_INPUT_SCHEMA,
            output_schema=_STEP_OUTPUT_SCHEMA,
            preconditions=['has_manuscript', 'has_review'],
            side_effects='none',
            timeout_s=12.0,
            idempotent=True,
            parallel_safe=True,
            retry_policy=dict(default_retry),
            permission_level='read_only',
            task_types=('readiness',),
            openjiuwen_compatible=True,
            mcp_mapped=False,
            order=_v5_order('submission_readiness', 50),
            produces=('has_readiness',),
            depends_on_tools=('deterministic_audit',),
        ),
        ToolCapability(
            name='consistency_impact',
            title=_v5_title('consistency_impact', '跨段落/跨表格一致性影响网络分析'),
            description=_v5_desc('consistency_impact', '追踪已检出冲突在多文件源码、正文段落与表格单元间的联动影响范围。'),
            track='A_deterministic',
            input_schema=_DOC_AND_REVIEW_INPUT_SCHEMA,
            output_schema=_STEP_OUTPUT_SCHEMA,
            preconditions=['has_manuscript', 'has_review'],
            side_effects='none',
            timeout_s=15.0,
            idempotent=True,
            parallel_safe=True,
            retry_policy=dict(default_retry),
            permission_level='read_only',
            task_types=('consistency',),
            openjiuwen_compatible=True,
            mcp_mapped=False,
            order=_v5_order('consistency_impact', 60),
            produces=('has_consistency_network',),
            depends_on_tools=('deterministic_audit', 'qualifier_disambiguation'),
        ),
        ToolCapability(
            name='evidence_intelligence',
            title='V6 证据链充分性与溯源智能研判',
            description=(
                '基于真实证据链与轨道 A 工单逐条核算多锚点支撑度、未绑定缺口、跨文件影响密度与'
                '作者补证优先级（100% 本地确定性，绝不自动关闭任何工单）。'
            ),
            track='A_deterministic',
            input_schema=_DOC_AND_REVIEW_INPUT_SCHEMA,
            output_schema=_STEP_OUTPUT_SCHEMA,
            preconditions=['has_manuscript', 'has_review'],
            side_effects='local_state_write',
            timeout_s=15.0,
            idempotent=True,
            parallel_safe=True,
            retry_policy=dict(default_retry),
            permission_level='local_audit',
            task_types=('evidence_intel',),
            openjiuwen_compatible=True,
            mcp_mapped=False,
            order=65,
            produces=('has_evidence_intel',),
            depends_on_tools=('deterministic_audit',),
        ),
        ToolCapability(
            name='evidence_invalidation',
            title='V6 证据失效与依赖指纹追踪',
            description=(
                '为已锚定段落、表格与实验记录建立 SHA-256 证据依赖指纹；存在修订基线时精确识别'
                '已失活、上下文变动或缺失的旧证据锚点（0 模糊猜测）。'
            ),
            track='A_deterministic',
            input_schema={
                'type': 'object',
                'required': ['document'],
                'properties': {
                    'document': DOCUMENT_SCHEMA,
                    'review': {'type': 'object'},
                    'baseline_document': {'type': ['object', 'null']},
                },
            },
            output_schema=_STEP_OUTPUT_SCHEMA,
            preconditions=['has_manuscript', 'has_review'],
            side_effects='local_state_write',
            timeout_s=12.0,
            idempotent=True,
            parallel_safe=True,
            retry_policy=dict(default_retry),
            permission_level='local_audit',
            task_types=('invalidation',),
            openjiuwen_compatible=True,
            mcp_mapped=False,
            order=68,
            produces=('has_invalidation_baseline',),
            depends_on_tools=('deterministic_audit',),
        ),
        ToolCapability(
            name='venue_gap_analysis',
            title='V6 目标刊物投稿规范差距体检',
            description=(
                '对照目标会议/期刊（ACL、NeurIPS/ICML、Nature、IEEE/CVPR 或通用基准）核查可复现性、'
                '局限性、伦理与数据开源声明差距（仅作投稿前自查补齐，不预测录用）。'
            ),
            track='A_deterministic',
            input_schema={
                'type': 'object',
                'required': ['document'],
                'properties': {
                    'document': DOCUMENT_SCHEMA,
                    'review': {'type': 'object'},
                    'venue_target': {'type': 'string'},
                },
            },
            output_schema=_STEP_OUTPUT_SCHEMA,
            preconditions=['has_manuscript', 'has_review'],
            side_effects='none',
            timeout_s=12.0,
            idempotent=True,
            parallel_safe=True,
            retry_policy=dict(default_retry),
            permission_level='read_only',
            task_types=('venue_gap',),
            openjiuwen_compatible=True,
            mcp_mapped=False,
            order=72,
            depends_on_tools=('deterministic_audit', 'submission_readiness'),
        ),
        ToolCapability(
            name='rebuttal_preview',
            title=_v5_title('rebuttal_preview', '逐点审稿回复信与证据索引草拟'),
            description=_v5_desc('rebuttal_preview', '基于真实工单与逐字锚点确定性草拟逐点回复信，未决项显式标注待作者补证。'),
            track='A_deterministic',
            input_schema=_DOC_AND_REVIEW_INPUT_SCHEMA,
            output_schema=_STEP_OUTPUT_SCHEMA,
            preconditions=['has_manuscript', 'has_review'],
            side_effects='none',
            timeout_s=12.0,
            idempotent=True,
            parallel_safe=True,
            retry_policy={
                'max_retries': 1,
                'backoff_ms': 50,
                'retryable_errors': ['RuntimeError', 'TimeoutError', 'OSError'],
            },
            permission_level='read_only',
            task_types=('rebuttal',),
            openjiuwen_compatible=True,
            mcp_mapped=False,
            order=_v5_order('rebuttal_preview', 75),
            depends_on_tools=('deterministic_audit', 'evidence_intelligence', 'consistency_impact'),
        ),
        ToolCapability(
            name='react_deep_investigation',
            title=_v5_title('react_deep_investigation', 'openJiuwen ReAct 证据深度调查'),
            description=_v5_desc(
                'react_deep_investigation',
                '调用 openJiuwen 证据调查员对高风险工单执行逐字引文核查（未授权 allow_model 时保持本地离线）。',
            ),
            track='B_agent',
            input_schema={
                'type': 'object',
                'required': ['document', 'goal'],
                'properties': {
                    'document': DOCUMENT_SCHEMA,
                    'goal': {'type': 'string', 'maxLength': 1000},
                    'allow_model': {'type': 'boolean', 'default': False},
                },
            },
            output_schema=_STEP_OUTPUT_SCHEMA,
            preconditions=['has_manuscript', 'has_review', 'author_consent_if_model'],
            side_effects='external_read',
            timeout_s=45.0,
            idempotent=True,
            parallel_safe=False,
            retry_policy={
                'max_retries': 1,
                'backoff_ms': 250,
                'retryable_errors': ['RuntimeError', 'TimeoutError', 'ConnectionError'],
            },
            permission_level='external_consent_required',
            task_types=('investigation',),
            openjiuwen_compatible=True,
            mcp_mapped=False,
            order=_v5_order('react_deep_investigation', 80),
            depends_on_tools=('deterministic_audit', 'consistency_impact', 'evidence_intelligence'),
        ),
        ToolCapability(
            name='human_confirmation_gate',
            title='V6 作者人工确认审批关口（HITL）',
            description=(
                '对敏感操作（证据充分性确认、工单关闭提案、规则演进审批、最终作者报告定稿或外部副作用）'
                '自动暂停工作流并等待作者显式批准、退回或要求修订，全过程写入审计轨迹。'
            ),
            track='human_gate',
            input_schema={
                'type': 'object',
                'required': ['action_type', 'reason'],
                'properties': {
                    'action_type': {
                        'type': 'string',
                        'enum': [
                            'close_finding_proposal',
                            'approve_evolution',
                            'confirm_evidence_sufficiency',
                            'finalize_author_report',
                            'external_side_effect',
                        ],
                    },
                    'reason': {'type': 'string'},
                    'evidence_summary': {'type': 'string'},
                },
            },
            output_schema={
                'type': 'object',
                'required': ['checkpoint_id', 'decision', 'author_note'],
                'properties': {
                    'checkpoint_id': {'type': 'string'},
                    'decision': {'type': 'string', 'enum': ['approve', 'reject', 'request_revision']},
                    'author_note': {'type': 'string'},
                },
            },
            preconditions=['has_review'],
            side_effects='author_decision_required',
            timeout_s=86400.0,
            idempotent=False,
            parallel_safe=False,
            retry_policy={
                'max_retries': 0,
                'backoff_ms': 0,
                'retryable_errors': [],
            },
            permission_level='human_approval_required',
            task_types=('human_checkpoint',),
            openjiuwen_compatible=True,
            mcp_mapped=False,
            order=90,
            depends_on_tools=('deterministic_audit', 'evidence_intelligence'),
        ),
        # ---------------------------------------------------------------------
        # V7 General-Purpose Capability Extensions (Tools 13-16)
        # ---------------------------------------------------------------------
        ToolCapability(
            name='claim_strength_audit',
            title='V7 主张强度与无证据因果宣称审计',
            description=(
                '通用扫描稿件中缺乏逐行实验记录、对照表格、统计检验或文献支撑的定量因果主张及'
                '观察性/概念性因果外推，严格按诚实边界标注「证据不足，暂不能确认」（绝不臆断造假）。'
            ),
            track='A_deterministic',
            input_schema=_DOC_AND_REVIEW_INPUT_SCHEMA,
            output_schema=_STEP_OUTPUT_SCHEMA,
            preconditions=['has_manuscript'],
            side_effects='none',
            timeout_s=10.0,
            idempotent=True,
            parallel_safe=True,
            retry_policy=dict(default_retry),
            permission_level='read_only',
            task_types=('claim_strength', 'causal_overclaim', 'evidence_gap', 'insufficient_evidence'),
            openjiuwen_compatible=True,
            mcp_mapped=False,
            order=62,
            produces=('has_claim_strength_audit',),
            depends_on_tools=('deterministic_audit',),
            version_tier='v7',
        ),
        ToolCapability(
            name='multimodal_figure_audit',
            title='V7 多模态图表与正文数值一致性审计',
            description=(
                '惰性对接 prototype.multimodal_figure_engine 对配图坐标轴、图例与正文数值执行'
                '跨模态核对；未挂载可选引擎时诚实返回 unavailable（0 伪造结论）。'
            ),
            track='A_deterministic',
            input_schema=_DOC_AND_REVIEW_INPUT_SCHEMA,
            output_schema=_STEP_OUTPUT_SCHEMA,
            preconditions=['has_manuscript'],
            side_effects='none',
            timeout_s=20.0,
            idempotent=True,
            parallel_safe=True,
            retry_policy=dict(default_retry),
            permission_level='read_only',
            task_types=('multimodal_figure', 'figure_audit', 'visual_consistency'),
            openjiuwen_compatible=True,
            mcp_mapped=False,
            order=66,
            produces=('has_multimodal_figure_audit',),
            depends_on_tools=('deterministic_audit',),
            version_tier='v7',
        ),
        ToolCapability(
            name='cross_paper_verification',
            title='V7 跨论文引用证据与基线数据核验',
            description=(
                '惰性对接 prototype.cross_paper_evidence 对跨文献引用主张与基线数据执行核验；'
                '未挂载可选引擎时诚实返回 unavailable（0 伪造结论）。'
            ),
            track='A_deterministic',
            input_schema=_DOC_AND_REVIEW_INPUT_SCHEMA,
            output_schema=_STEP_OUTPUT_SCHEMA,
            preconditions=['has_manuscript'],
            side_effects='none',
            timeout_s=20.0,
            idempotent=True,
            parallel_safe=True,
            retry_policy=dict(default_retry),
            permission_level='read_only',
            task_types=('cross_paper', 'citation_verification', 'prior_art_check'),
            openjiuwen_compatible=True,
            mcp_mapped=False,
            order=67,
            produces=('has_cross_paper_verification',),
            depends_on_tools=('deterministic_audit',),
            version_tier='v7',
        ),
        ToolCapability(
            name='rebuttal_verification',
            title='V7 审稿回复信与修订稿表格/数值一致性核验',
            description=(
                '解析作者审稿回复信中的表格数值更新、样本量修正、统计检验补充与章节改动宣称，'
                '逐项对照修订稿实际表格单元格与正文段落，精准检出未落实或冲突项。'
            ),
            track='A_deterministic',
            input_schema={
                'type': 'object',
                'required': ['document'],
                'properties': {
                    'document': DOCUMENT_SCHEMA,
                    'rebuttal_text': {'type': ['string', 'null']},
                    'reviewer_comments': {'type': ['array', 'string', 'null']},
                    'previous_document': {'type': ['object', 'null']},
                },
            },
            output_schema=_STEP_OUTPUT_SCHEMA,
            preconditions=['has_manuscript', 'has_rebuttal'],
            side_effects='none',
            timeout_s=12.0,
            idempotent=True,
            parallel_safe=True,
            retry_policy=dict(default_retry),
            permission_level='read_only',
            task_types=('rebuttal', 'revision_verification', 'table_cell_check'),
            openjiuwen_compatible=True,
            mcp_mapped=False,
            order=69,
            produces=('has_rebuttal_verification',),
            depends_on_tools=('deterministic_audit',),
            version_tier='v7',
        ),
    ]


class ToolCapabilityRegistry:
    """Central V6 registry of executable tools, capability matching & DAG validation."""

    def __init__(self, capabilities: list[ToolCapability] | None = None):
        self._tools: dict[str, ToolCapability] = {}
        for cap in (capabilities if capabilities is not None else _build_default_capabilities()):
            self.register(cap)

    def register(self, capability: ToolCapability) -> None:
        if not isinstance(capability, ToolCapability):
            raise TypeError('必须注册 ToolCapability 实例。')
        self._tools[capability.name] = capability

    def get(self, name: str) -> ToolCapability | None:
        return self._tools.get(name)

    def require(self, name: str) -> ToolCapability:
        cap = self._tools.get(name)
        if cap is None:
            raise KeyError(f'未注册的工具能力：{name}')
        return cap

    def list_tools(self, *, include_v7: bool = True) -> list[ToolCapability]:
        tools = self._tools.values()
        if not include_v7:
            tools = [c for c in tools if c.version_tier == 'v6']
        return sorted(tools, key=lambda c: (c.order, c.name))

    def names(self, *, include_v7: bool = True) -> list[str]:
        return [c.name for c in self.list_tools(include_v7=include_v7)]

    def select_tools_for_goal(
        self,
        goal: str,
        context: dict[str, Any] | None = None,
        *,
        extra_tools: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Select tools declaratively by matching semantic `task_types` + `preconditions`."""
        goal_clean = str(goal or '').strip()
        if not goal_clean:
            raise ValueError('任务目标 goal 不能为空。')

        profile, available_preconditions, allow_model = _extract_context_state(context)
        inferred_types = _infer_goal_task_types(goal_clean, context)
        inferred_set = set(inferred_types)
        is_comprehensive = bool(_COMPREHENSIVE_GOAL_RE.search(goal_clean))

        selected_names: dict[str, list[str]] = {}
        explicit_extras = [str(t).strip() for t in (extra_tools or []) if str(t).strip()]

        # 1. Always ground manuscript audits in baseline 'audit' capability when registered.
        if 'deterministic_audit' in self._tools:
            selected_names['deterministic_audit'] = ['audit']

        # 2. Capability-driven matching via declared `task_types`.
        for cap in self.list_tools():
            if cap.name == 'deterministic_audit':
                continue
            matched = [t for t in cap.task_types if t in inferred_set]
            if matched:
                selected_names[cap.name] = matched

        # 3. Broad/comprehensive goals expand to precondition-satisfied deterministic audit tools
        #    while leaving `evidence_intelligence` free to be dynamically spliced mid-run when
        #    confirmed conflicts emerge (unless already explicitly requested in goal).
        if is_comprehensive or (not inferred_set - {'audit'}):
            for cap in self.list_tools():
                if cap.name in selected_names:
                    continue
                if cap.track != 'A_deterministic':
                    continue
                if cap.name in (
                    'evidence_intelligence',
                    'evidence_invalidation',
                    'venue_gap_analysis',
                    'rebuttal_preview',
                    'rebuttal_verification',
                    'multimodal_figure_audit',
                    'cross_paper_verification',
                ):
                    continue
                # Include optional tools automatically only when their document preconditions exist
                doc_preconds = [p for p in cap.preconditions if p != 'has_review']
                if all(p in available_preconditions for p in doc_preconds):
                    selected_names[cap.name] = ['comprehensive_adaptive']

        # 3b. When goal asks for consistency / conclusions / claims checks, also include
        #     `claim_strength_audit` so unsupported quantitative causal claims are never missed.
        if (
            'claim_strength_audit' in self._tools
            and 'claim_strength_audit' not in selected_names
            and ('consistency' in inferred_set or is_comprehensive)
            and 'has_manuscript' in available_preconditions
        ):
            selected_names['claim_strength_audit'] = ['consistency_claim_strength']

        # 4. Explicit extra tools requested by caller (e.g., manual replan).
        for tool_name in explicit_extras:
            if tool_name not in self._tools:
                raise ValueError(f'请求的额外工具未在能力注册表中登记：{tool_name}')
            selected_names.setdefault(tool_name, ['explicit_request'])

        ordered_caps = sorted(
            (self._tools[name] for name in selected_names),
            key=lambda c: (c.order, c.name),
        )

        # Compute cumulative preconditions produced by upstream selected tools.
        produced_so_far: set[str] = set(available_preconditions)
        selected_set = {c.name for c in ordered_caps}
        output: list[dict[str, Any]] = []

        for cap in ordered_caps:
            missing = [p for p in cap.preconditions if p not in produced_so_far]
            deps = [d for d in cap.depends_on_tools if d in selected_set]
            if cap.name != 'deterministic_audit' and not deps and 'deterministic_audit' in selected_set:
                deps = ['deterministic_audit']

            matched_types = selected_names[cap.name]
            if matched_types == ['comprehensive_adaptive']:
                reason = f"按稿件结构与全面核查目标自适应匹配工具（能力标签：{', '.join(cap.task_types)}）。"
            elif matched_types == ['explicit_request']:
                reason = f"由作者/编排器显式追加工具（能力标签：{', '.join(cap.task_types)}）。"
            else:
                reason = f"目标命中语义能力 [{', '.join(matched_types)}]，匹配注册工具 `{cap.name}`。"
            if missing:
                reason += f" 注意：当前缺少前置条件 [{', '.join(missing)}]，执行时将诚实标记为前置条件跳过。"

            output.append({
                'tool_name': cap.name,
                'title': cap.title,
                'description': cap.description,
                'track': cap.track,
                'task_types': list(cap.task_types),
                'matched_task_types': matched_types,
                'preconditions': list(cap.preconditions),
                'preconditions_met': len(missing) == 0,
                'missing_preconditions': missing,
                'side_effects': cap.side_effects,
                'permission_level': cap.permission_level,
                'idempotent': cap.idempotent,
                'parallel_safe': cap.parallel_safe,
                'timeout_s': cap.timeout_s,
                'retry_policy': dict(cap.retry_policy),
                'openjiuwen_compatible': cap.openjiuwen_compatible,
                'mcp_mapped': cap.mcp_mapped,
                'depends_on_tools': deps,
                'requires_model_consent': bool(cap.track == 'B_agent' and allow_model),
                'reason': reason,
                'order': cap.order,
            })
            produced_so_far.update(cap.produces)

        return output

    def validate_dag(
        self,
        steps: list[dict[str, Any]],
        *,
        check_registered_tools: bool = True,
    ) -> dict[str, Any]:
        """Validate step execution DAG with Kahn's topological sort & cycle detection."""
        if not isinstance(steps, list):
            return {
                'valid': False,
                'topological_order': [],
                'parallel_layers': [],
                'has_cycle': False,
                'cycle_nodes': [],
                'missing_dependencies': [],
                'duplicate_step_ids': [],
                'unknown_tools': [],
                'errors': ['steps 必须为列表。'],
            }

        errors: list[str] = []
        duplicate_step_ids: list[str] = []
        missing_dependencies: list[dict[str, str]] = []
        unknown_tools: list[str] = []
        step_ids: list[str] = []
        seen_ids: set[str] = set()
        deps_by_id: dict[str, list[str]] = {}

        for idx, step in enumerate(steps):
            if not isinstance(step, dict):
                errors.append(f'第 {idx + 1} 项步骤不是合法对象。')
                continue
            sid = str(step.get('step_id') or '').strip()
            if not sid:
                errors.append(f'第 {idx + 1} 项步骤缺少非空 step_id。')
                continue
            if sid in seen_ids:
                if sid not in duplicate_step_ids:
                    duplicate_step_ids.append(sid)
                errors.append(f'检测到重复 step_id：{sid}')
                continue
            seen_ids.add(sid)
            step_ids.append(sid)
            raw_deps = step.get('depends_on')
            deps = [str(d).strip() for d in raw_deps if str(d).strip()] if isinstance(raw_deps, list) else []
            deps_by_id[sid] = deps

            if check_registered_tools:
                tname = step.get('tool_name')
                if isinstance(tname, str) and tname.strip() and tname not in self._tools:
                    if tname not in unknown_tools:
                        unknown_tools.append(tname)
                    errors.append(f'步骤 {sid} 引用了未注册工具：{tname}')

        # Detect missing dependencies & build adjacency list for Kahn's algorithm.
        in_degree: dict[str, int] = {sid: 0 for sid in step_ids}
        adjacency: dict[str, list[str]] = {sid: [] for sid in step_ids}

        for sid in step_ids:
            unique_deps = list(dict.fromkeys(deps_by_id[sid]))
            for dep in unique_deps:
                if dep not in seen_ids:
                    missing_dependencies.append({'step_id': sid, 'missing_dependency': dep})
                    errors.append(f'步骤 {sid} 依赖不存在的节点：{dep}')
                    continue
                adjacency[dep].append(sid)
                in_degree[sid] += 1

        # Kahn's algorithm (wave-by-wave to compute deterministic topological order + parallel layers).
        queue: deque[str] = deque(sid for sid in step_ids if in_degree[sid] == 0)
        topological_order: list[str] = []
        parallel_layers: list[list[str]] = []

        while queue:
            layer_size = len(queue)
            current_layer: list[str] = []
            for _ in range(layer_size):
                node = queue.popleft()
                current_layer.append(node)
                topological_order.append(node)
                for nxt in adjacency[node]:
                    in_degree[nxt] -= 1
                    if in_degree[nxt] == 0:
                        queue.append(nxt)
            if current_layer:
                parallel_layers.append(current_layer)

        cycle_nodes = [sid for sid in step_ids if in_degree[sid] > 0]
        has_cycle = len(cycle_nodes) > 0
        if has_cycle:
            errors.append(f"DAG 检测到环依赖，受阻塞节点：{', '.join(cycle_nodes)}")

        valid = (
            not errors
            and not has_cycle
            and not missing_dependencies
            and not duplicate_step_ids
            and not unknown_tools
        )
        return {
            'valid': valid,
            'topological_order': topological_order,
            'parallel_layers': parallel_layers,
            'has_cycle': has_cycle,
            'cycle_nodes': cycle_nodes,
            'missing_dependencies': missing_dependencies,
            'duplicate_step_ids': duplicate_step_ids,
            'unknown_tools': unknown_tools,
            'errors': errors,
        }

    def export_manifest(self, *, include_v7: bool = False) -> dict[str, Any]:
        """Export full serializable capability catalog for UI drawer and HTTP APIs.

        Defaults to `include_v7=False` (12 canonical V6 tools) for strict V6 API/test
        backward compatibility; pass `include_v7=True` or call `export_v7_manifest()`
        to inspect all 16 V6+V7 registered capabilities.
        """
        all_tools = self.list_tools(include_v7=True)
        tools = all_tools if include_v7 else self.list_tools(include_v7=False)
        track_counts = {
            track: sum(1 for c in tools if c.track == track)
            for track in VALID_TRACKS
        }
        all_task_types = sorted({t for c in tools for t in c.task_types})
        return {
            'schema': SCHEMA_V7 if include_v7 else SCHEMA,
            'tool_count': len(tools),
            'total_registered_tools': len(all_tools),
            'v7_extensions_count': sum(1 for c in all_tools if c.version_tier == 'v7'),
            'tracks': track_counts,
            'mcp_mapped_count': sum(1 for c in tools if c.mcp_mapped),
            'openjiuwen_compatible_count': sum(1 for c in tools if c.openjiuwen_compatible),
            'task_types': all_task_types,
            'tools': [c.to_dict() for c in tools],
            'epistemic_notice': REGISTRY_EPISTEMIC_NOTICE,
        }


_DEFAULT_REGISTRY: ToolCapabilityRegistry | None = None


def get_default_registry() -> ToolCapabilityRegistry:
    """Return the singleton default V6 ToolCapabilityRegistry (12 real capabilities)."""
    global _DEFAULT_REGISTRY
    if _DEFAULT_REGISTRY is None:
        _DEFAULT_REGISTRY = ToolCapabilityRegistry()
    return _DEFAULT_REGISTRY


def select_tools_for_goal(
    goal: str,
    context: dict[str, Any] | None = None,
    *,
    extra_tools: list[str] | None = None,
) -> list[dict[str, Any]]:
    return get_default_registry().select_tools_for_goal(goal, context, extra_tools=extra_tools)


def validate_dag(
    steps: list[dict[str, Any]],
    *,
    check_registered_tools: bool = True,
) -> dict[str, Any]:
    return get_default_registry().validate_dag(steps, check_registered_tools=check_registered_tools)


def export_manifest(*, include_v7: bool = False) -> dict[str, Any]:
    return get_default_registry().export_manifest(include_v7=include_v7)


def export_v7_manifest() -> dict[str, Any]:
    """Export the full 16-tool V7 capability manifest (12 V6 + 4 V7 extensions)."""
    return get_default_registry().export_manifest(include_v7=True)
