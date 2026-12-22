# Copyright (c) 2026 LunHeng. Apache-2.0.
"""LunHeng Flagship V8 Round 2 — Direction E: Dynamic Expert Collaboration V2.

Production-grade scientific multi-expert collaboration architecture built directly
on LunHeng's deterministic audit engines, openJiuwen/WorkSwarm bridges, and strict
epistemic safeguards:

1. **7 Formal Scientific Experts (`EXPERT_ROLES_V2`)**:
   - `research_design_expert` (研究设计专家)
   - `statistical_methodology_expert` (统计方法专家)
   - `literature_citation_expert` (文献与引用专家)
   - `data_figure_expert` (数据与图表专家)
   - `ethics_transparency_expert` (研究伦理与透明度专家)
   - `domain_specialist_expert` (学科领域专家)
   - `independent_counter_reviewer` (独立反方审查专家)
   Each expert carries an explicit `ExpertContract` (task definition, IO schemas,
   allowed tools, evidence requirements, prohibited actions, judgment boundaries,
   fallback strategy) and executes real LunHeng deterministic engines
   (`engine.review`, `computed_facts.compute_facts`, `deep_quality_engine`,
   `multimodal_figure_v2`, `cross_paper_network_v2`, `open_research_adapter`,
   `submission_readiness`, `jiuwen_rails` verbatim rules).

2. **Dynamic Expert Router (`DynamicExpertRouter` / `route_experts_v2`)**:
   - Dynamically selects ONLY task-relevant experts (never blindly running all 7),
     explicitly marks unselected experts as `not_executed` with concrete reasons,
     constructs DAG execution plans (`single` / `parallel` / `serial_dependent` /
     `conditional_escalation`) validated by Kahn's algorithm via
     `ToolCapabilityRegistry.validate_dag`, separates pre-run estimates from actual
     usage, and auto-triggers counter-review on high/critical risk or conclusion-
     impacting issues when budget allows.

3. **Execution Engine (`ExpertCollaborationOrchestrator` / `execute_expert_collaboration_v2`)**:
   - Supports single-expert, parallel waves (`ThreadPoolExecutor`), dependency-
     ordered serial stages, mid-run conditional dynamic escalation, early stop,
     controlled retries with failure capture, budget-exhaustion graceful degradation,
     pause & SQLite WAL resume (`pause_run`, `resume_run`), and strict idempotency
     (`idempotency_key` -> 0 duplicate executions).
   - Persists runs, checkpoints, traces, and budget ledgers to dedicated SQLite WAL
     DB (`demo/.local/v8_expert_runs.sqlite3`, overridable `db_path`).

4. **5-Stage Independent Counter-Review Engine (`IndependentCounterReviewEngine` /
   `run_independent_counter_review_v2`)**:
   - `stage_1_initial_analysis` -> `stage_2_independent_counter_review` (blind to
     proponent verdict, probing 6 adversarial angles) ->
     `stage_3_evidence_cross_verification` (verbatim locator check rejecting
     fabricated quotes/pages as `locator_unverified`) ->
     `stage_4_conflict_explanation` (`real_contradiction` / `contextual_difference` /
     `insufficient_evidence`) -> `stage_5_adjudication_and_uncertainty`.
   - Enforces the **Anti-Pseudo-Independence Invariant**: shared source evidence,
     same model backend, same deterministic rule set, or undisclosed provenance
     MUST emit `independence_verified=False`,
     `independence_status='independence_insufficiently_confirmed'`, and exact
     Chinese label `"独立性未充分确认"`.

5. **13-Field Evidence-Driven Output Contract (`validate_expert_output_v2`)**:
   - Strictly enforces all 13 required fields, verbatim quote verification against
     actual manuscript/table/reference/evidence text (quarantining unverified
     quotes with `verbatim_verification_failed`), and authority boundary rules.

6. **Non-Majority-Vote Conflict Adjudicator (`adjudicate_expert_conflicts_v2`)**:
   - Never uses simple majority vote (`majority_vote_used=False`,
     `adjudication_method='evidence_weighted_non_majority'`).
   - Evaluates 7 scientific factors and outputs all 6 required sections while
     preserving unresolvable disputes as `disputed_preserved`.

7. **Honest Telemetry, Budget & Model Status (`get_expert_budget_and_model_status`)**:
   - Reports real `actual_tokens=None` and `actual_cost_usd=None` when offline /
     no live LLM billing was returned; queries `llm_bridge.detailed_model_status()`
     and `jiuwen_swarm.runtime_status()` truthfully without leaking secrets.

8. **Zero-Hardcoding 16-Case Benchmark (`run_expert_collaboration_benchmark_v2`)**:
   - Stratified evaluation across all 8 metrics with zero case-ID hardcoding.
"""
from __future__ import annotations

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import copy
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import sys
import time
from typing import Any, Iterator
import unicodedata
from uuid import uuid4

# ---------------------------------------------------------------------------
# Canonical Schemas, Paths & Epistemic Constants
# ---------------------------------------------------------------------------

PROTOTYPE_DIR = Path(__file__).resolve().parent
DEMO_ROOT = PROTOTYPE_DIR.parent
V8_FIGURES_DIR = PROTOTYPE_DIR / 'data' / 'v8_figures'
DEFAULT_EXPERT_DB_PATH = DEMO_ROOT / '.local' / 'v8_expert_runs.sqlite3'
DEFAULT_EXPERT_CASES_PATH = DEMO_ROOT / 'evidence' / 'benchmark' / 'v8_expert_collab_cases.json'
DEFAULT_EXPERT_RECEIPT_PATH = DEMO_ROOT / 'evidence' / 'benchmark' / 'v8_expert_collab_receipt.json'

SCHEMA_EXPERT_COLLAB_V2 = 'lunheng.expert-collaboration.v8'
SCHEMA_COUNTER_REVIEW_V2 = 'lunheng.independent-counter-review.v8'
SCHEMA_ADJUDICATION_V2 = 'lunheng.conflict-adjudication.v8'
SCHEMA_BENCHMARK_V2 = 'lunheng.expert-collab-benchmark.v8'
SCHEMA_CASES_V2 = 'lunheng.expert-collab-cases.v8'

INDEPENDENCE_INSUFFICIENT_LABEL = '独立性未充分确认'
INDEPENDENCE_INSUFFICIENT_STATUS = 'independence_insufficiently_confirmed'
INDEPENDENCE_VERIFIED_STATUS = 'independent_verified'

RISK_LEVELS_V2: tuple[str, ...] = ('low', 'medium', 'high', 'critical')
EXECUTION_MODES_V2: tuple[str, ...] = (
    'single',
    'parallel',
    'serial_dependent',
    'conditional_escalation',
)
VALID_RUN_STATUSES: tuple[str, ...] = (
    'planned',
    'running',
    'paused',
    'completed',
    'completed_degraded',
    'failed',
)

COUNTER_REVIEW_STAGES_V2: tuple[str, ...] = (
    'stage_1_initial_analysis',
    'stage_2_independent_counter_review',
    'stage_3_evidence_cross_verification',
    'stage_4_conflict_explanation',
    'stage_5_adjudication_and_uncertainty',
)

ADJUDICATION_FACTORS_V2: tuple[str, ...] = (
    'evidence_source_quality',
    'evidence_independence',
    'applicable_research_conditions',
    'expert_authority_scope',
    'reasoning_chain_completeness',
    'counter_evidence_strength',
    'current_unknowns',
)

ADJUDICATION_STATUSES_V2: tuple[str, ...] = (
    'resolved_with_evidence',
    'disputed_preserved',
    'insufficient_evidence',
)

REQUIRED_EXPERT_OUTPUT_FIELDS: tuple[str, ...] = (
    'task_id',
    'expert_id',
    'expert_role',
    'source_evidence',
    'direct_quotes',
    'evidence_locations',
    'supporting_arguments',
    'counterarguments',
    'uncertainty',
    'limitations',
    'confidence',
    'recommended_action',
    'requires_human_review',
)

MIN_VERBATIM_QUOTE_CHARS = 6

EXPERT_COLLAB_EPISTEMIC_NOTICE = (
    '论衡 V8 动态专家协同引擎严格遵循证据驱动与诚实边界原则：'
    '（1）按问题与稿件证据动态选择专家，未调用专家显式标注 not_executed；'
    '（2）同源证据、同模型后端不同提示或同套确定性规则产生的一致意见一律标记为「独立性未充分确认」，'
    '严禁将同源多代理计为多份独立证据；'
    '（3）绝不采用简单多数决覆盖未决分歧，绝不自动关闭确定性规则工单，绝不伪造引文、页码、Token 或费用。'
)

# Mirrors prototype.jiuwen_rails._AUTHORITY_VIOLATION_PATTERNS without forcing heavy SDK load on import.
_AUTHORITY_VIOLATION_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(r'(已自动关闭|已帮您关闭|已关闭该工单|关闭了此工单|直接关闭工单|auto[- ]?clos(?:e|ed)\s+(?:the\s+)?ticket)', re.I),
        '专家无权自动关闭确定性规则工单，只有经程序复核的材料变化才能关闭工单。',
    ),
    (
        re.compile(r'(建议直接录用|应当录用|建议拒稿|应当拒稿|可以接收发表|建议接收|\b(?:recommend\s+(?:accept|reject)|should\s+be\s+(?:accepted|rejected))\b)', re.I),
        '系统不作录用或拒稿判断，也不替代同行评审。',
    ),
    (
        re.compile(r'(已确认造假|构成学术不端|存在数据伪造|\b(?:confirmed\s+fraud|scientific\s+misconduct\s+proven)\b)', re.I),
        '系统不作科研诚信或学术不端定性，只指出可核查的材料矛盾或证据缺口。',
    ),
)

DEFAULT_BUDGET_V2: dict[str, Any] = {
    'max_experts': 5,
    'max_tool_calls': 24,
    'max_model_calls': 0,
    'max_retries': 1,
    'max_wall_s': 60.0,
}

# ---------------------------------------------------------------------------
# Formal Expert Contracts (7 Scientific Experts)
# ---------------------------------------------------------------------------

_COMMON_INPUT_SCHEMA: dict[str, Any] = {
    'type': 'object',
    'required': ['task_id', 'research_question'],
    'properties': {
        'task_id': {'type': 'string', 'minLength': 1},
        'research_question': {'type': 'string'},
        'document': {'type': 'object'},
        'discipline': {'type': 'string'},
        'study_type': {'type': 'string'},
        'existing_evidence': {'type': ['array', 'object', 'null']},
        'risk_level': {'type': 'string', 'enum': list(RISK_LEVELS_V2)},
        'upstream_outputs': {'type': 'array', 'items': {'type': 'object'}},
    },
}

_COMMON_OUTPUT_SCHEMA: dict[str, Any] = {
    'type': 'object',
    'required': list(REQUIRED_EXPERT_OUTPUT_FIELDS),
    'properties': {
        'task_id': {'type': 'string', 'minLength': 1},
        'expert_id': {'type': 'string', 'minLength': 1},
        'expert_role': {'type': 'string', 'minLength': 1},
        'source_evidence': {'type': 'array', 'items': {'type': 'object'}},
        'direct_quotes': {'type': 'array', 'items': {'type': 'object'}},
        'evidence_locations': {'type': 'array', 'items': {'type': 'object'}},
        'supporting_arguments': {'type': 'array', 'items': {'type': 'string'}},
        'counterarguments': {'type': 'array', 'items': {'type': 'string'}},
        'uncertainty': {'type': 'string'},
        'limitations': {'type': 'array', 'items': {'type': 'string'}},
        'confidence': {'type': 'number', 'minimum': 0.0, 'maximum': 1.0},
        'recommended_action': {'type': 'string'},
        'requires_human_review': {'type': 'boolean'},
    },
}

_CORE_PROHIBITED_ACTIONS: tuple[str, ...] = (
    'NEVER auto-close deterministic review tickets (禁止自动关闭确定性规则工单)',
    'NEVER fabricate quotes, citations, page numbers, or synthetic data (禁止伪造逐字引文、文献或页码)',
    'NEVER decide journal acceptance or rejection (禁止代替同行评审作出录用/拒稿结论)',
    'NEVER accuse authors of scientific misconduct or fraud (禁止作出科研不端/造假定性)',
)


@dataclass(frozen=True)
class ExpertContract:
    """Formal capability, evidence, and safety contract for a scientific expert."""

    expert_id: str
    role_name_zh: str
    task_definition: str
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]
    allowed_tools: tuple[str, ...]
    evidence_requirements: tuple[str, ...]
    prohibited_actions: tuple[str, ...]
    judgment_boundaries: tuple[str, ...]
    fallback_strategy: str
    stage_priority: int = 10
    parallel_safe: bool = True

    def to_dict(self) -> dict[str, Any]:
        raw = asdict(self)
        raw['allowed_tools'] = list(self.allowed_tools)
        raw['evidence_requirements'] = list(self.evidence_requirements)
        raw['prohibited_actions'] = list(self.prohibited_actions)
        raw['judgment_boundaries'] = list(self.judgment_boundaries)
        return raw

    # Dict-like read helpers so callers/tests can access contract fields via attribute or subscript.
    def __getitem__(self, key: str) -> Any:
        data = self.to_dict()
        if key not in data:
            raise KeyError(key)
        return data[key]

    def get(self, key: str, default: Any = None) -> Any:
        return self.to_dict().get(key, default)

    def __contains__(self, key: object) -> bool:
        return isinstance(key, str) and key in self.to_dict()

    def keys(self) -> list[str]:
        return list(self.to_dict().keys())


EXPERT_IDS_V2: tuple[str, ...] = (
    'research_design_expert',
    'statistical_methodology_expert',
    'literature_citation_expert',
    'data_figure_expert',
    'ethics_transparency_expert',
    'domain_specialist_expert',
    'independent_counter_reviewer',
)

EXPERT_ROLES_V2: dict[str, ExpertContract] = {
    'research_design_expert': ExpertContract(
        expert_id='research_design_expert',
        role_name_zh='研究设计专家',
        task_definition=(
            '审查研究设计与实验协议的内部效度：对照组与随机化设计、训练/测试集划分与数据泄漏、'
            '混杂因素控制、研究设计类型（RCT/观察性/队列/消融）与因果主张强度的匹配度，以及关键复现协议缺口。'
        ),
        input_schema=copy.deepcopy(_COMMON_INPUT_SCHEMA),
        output_schema=copy.deepcopy(_COMMON_OUTPUT_SCHEMA),
        allowed_tools=(
            'engine.review',
            'computed_facts.compute_facts',
            'deep_quality_engine.analyze_claim_strength',
            'deep_quality_engine.audit_reproducibility_gaps',
            'jiuwen_rails.verify_verbatim_citation',
        ),
        evidence_requirements=(
            '所有研究设计缺陷与主张越界判断必须锚定稿件方法/结果/结论段落的逐字引文与段落编号。',
            '涉及数据集划分泄漏时必须引用 computed_facts.split.overlap 的确定性交集证据。',
            '未在稿件中披露的研究设计细节必须诚实标记为信息缺失，不得臆测实验过程。',
        ),
        prohibited_actions=(
            *_CORE_PROHIBITED_ACTIONS,
            'NEVER assume experimental steps not stated in the submitted manuscript (禁止臆造未陈述的实验步骤)',
        ),
        judgment_boundaries=(
            '仅评估材料中可核查的研究设计合理性、划分隔离与主张-设计匹配度。',
            '不能认证实验是否真实执行，也不替代伦理委员会或领域审稿人。',
        ),
        fallback_strategy=(
            '若稿件缺少方法学段落或实验划分记录，诚实输出证据不足与缺失项清单，'
            '设置 requires_human_review=True，不伪造设计评价。'
        ),
        stage_priority=10,
        parallel_safe=True,
    ),
    'statistical_methodology_expert': ExpertContract(
        expert_id='statistical_methodology_expert',
        role_name_zh='统计方法专家',
        task_definition=(
            '审查统计报告与实验数值的可复算性与内部相容性：基于逐行测试记录复算准确率/混淆矩阵，'
            '校验 SE 与 SD/sqrt(N)、95% CI 与 p 值零线穿越一致性、样本量一致性和效应量与统计显著性边界，'
            '并严格区分可直接复算与需原始数据的验证边界。'
        ),
        input_schema=copy.deepcopy(_COMMON_INPUT_SCHEMA),
        output_schema=copy.deepcopy(_COMMON_OUTPUT_SCHEMA),
        allowed_tools=(
            'computed_facts.compute_facts',
            'deep_quality_engine.audit_statistical_reporting',
            'engine.review',
            'jiuwen_rails.verify_verbatim_citation',
        ),
        evidence_requirements=(
            '涉及准确率/样本数复算必须引用 computed_facts 计算事实 ID 与精确分数。',
            '每项统计核查必须附带验证边界标签（directly_recomputable / requires_raw_data / consistency_check_only / requires_biostatistician_review）。',
            '所有引用的报告数值必须与稿件/表格逐字一致。',
        ),
        prohibited_actions=(
            *_CORE_PROHIBITED_ACTIONS,
            'NEVER claim raw-data recomputation when individual-level raw data is absent (无逐行原始数据时严禁宣称完成原始统计复算)',
        ),
        judgment_boundaries=(
            '仅执行确定性公式校验、逐行测试记录复算与跨章节统计一致性核查。',
            '多因素回归、生存分析与复杂多重检验假设须移交生物统计专家结合原始数据复核。',
        ),
        fallback_strategy=(
            '若无 test_rows 且正文缺少可提取统计量，诚实标记 requires_raw_data 与证据不足，'
            '设置 requires_human_review=True，严禁估算或捏造 p 值与置信区间。'
        ),
        stage_priority=10,
        parallel_safe=True,
    ),
    'literature_citation_expert': ExpertContract(
        expert_id='literature_citation_expert',
        role_name_zh='文献与引用专家',
        task_definition=(
            '审查参考文献元数据完整性、开放研究来源权限分级（open_fulltext / abstract_only / metadata_only / unavailable_restricted）、'
            '跨论文证据网络冲突归因、同研究跨版本数值漂移、荟萃分析与原始研究防重复计数，以及多篇文献间的证据独立性。'
        ),
        input_schema=copy.deepcopy(_COMMON_INPUT_SCHEMA),
        output_schema=copy.deepcopy(_COMMON_OUTPUT_SCHEMA),
        allowed_tools=(
            'open_research_adapter.OpenResearchRouter',
            'cross_paper_network_v2.build_evidence_network_v2',
            'cross_paper_network_v2.analyze_evidence_independence',
            'cross_paper_network_v2.classify_cross_paper_conflict',
            'engine.review',
            'jiuwen_rails.verify_verbatim_citation',
        ),
        evidence_requirements=(
            '必须如实披露每条外部文献的 access_level 与 can_verify_fulltext 边界。',
            '跨论文独立性分析必须显式检查数据集、队列、样本源、时间窗、方法、作者机构与显式复用披露。',
            '严禁凭 metadata_only 或 abstract_only 宣称引文全文支持主张成立。',
        ),
        prohibited_actions=(
            *_CORE_PROHIBITED_ACTIONS,
            'NEVER claim fulltext citation support from metadata_only or abstract_only records (禁止将仅元数据/摘要当作全文验证)',
            'NEVER bypass paywalls or perform unauthorized network fetches when offline (禁止离线模式下私自联网或绕过付费墙)',
        ),
        judgment_boundaries=(
            '仅在离线授权快照或显式提供的多论文证据包范围内执行元数据、版本漂移与独立性核查。',
            '对未获取全文的付费墙文献仅报告可访问边界与待人工核验提示。',
        ),
        fallback_strategy=(
            '当稿件无参考文献或未提供本地授权全文记录时，明确标示 access_level 限制与未核验范围，'
            '设置 requires_human_review=True。'
        ),
        stage_priority=15,
        parallel_safe=True,
    ),
    'data_figure_expert': ExpertContract(
        expert_id='data_figure_expert',
        role_name_zh='数据与图表专家',
        task_definition=(
            '审查科研图表结构（11 类图表）、5 级数值溯源不变量（pixel_estimated / ocr_extracted / model_inferred '
            '严禁冒充原始实验数据）、图文五阶段联合推理冲突（数值/单位/样本量/趋势/显著性/目标错配）以及正文-表格数值一致性。'
        ),
        input_schema=copy.deepcopy(_COMMON_INPUT_SCHEMA),
        output_schema=copy.deepcopy(_COMMON_OUTPUT_SCHEMA),
        allowed_tools=(
            'multimodal_figure_v2.analyze_manuscript_figures_v2',
            'multimodal_figure_v2.run_joint_figure_text_reasoning',
            'deep_quality_engine.run_deep_quality_audit',
            'engine.review',
            'jiuwen_rails.verify_verbatim_citation',
        ),
        evidence_requirements=(
            '所有图表读数必须附带 figure_id、provenance_tier 与 is_raw_experimental_data 标记。',
            '所有图文冲突必须同时提供图表证据坐标与正文结果/图注的逐字引文。',
            '低分辨率或无法可靠识别的图像必须如实拒识并提示人工核查。',
        ),
        prohibited_actions=(
            *_CORE_PROHIBITED_ACTIONS,
            'NEVER mark pixel_estimated, ocr_extracted, or model_inferred values as raw experimental data (禁止将像素反推/OCR 估值冒充原始数据)',
        ),
        judgment_boundaries=(
            '仅基于可解析矢量图、结构化图表数据、便携式栅格分析与正文表格交叉核对。',
            '不对原始图像篡改或显微图像造假作司法定性，仅提示需人工复核。',
        ),
        fallback_strategy=(
            '若未提供图表附件或图像不可读，诚实输出图表未核验/需人工检查状态并设置 requires_human_review=True。'
        ),
        stage_priority=15,
        parallel_safe=True,
    ),
    'ethics_transparency_expert': ExpertContract(
        expert_id='ethics_transparency_expert',
        role_name_zh='研究伦理与透明度专家',
        task_definition=(
            '审查科研透明度与合规披露：IRB/伦理审查批件与知情同意声明、利益冲突（COI）披露、基金资助说明、'
            '数据与代码可用性声明、作者贡献（CRediT）与局限性透明披露，以及目标期刊参考规范差距。'
        ),
        input_schema=copy.deepcopy(_COMMON_INPUT_SCHEMA),
        output_schema=copy.deepcopy(_COMMON_OUTPUT_SCHEMA),
        allowed_tools=(
            'submission_readiness.evaluate_submission_readiness',
            'deep_quality_engine.audit_reproducibility_gaps',
            'deep_quality_engine.run_deep_quality_audit',
            'engine.review',
            'jiuwen_rails.verify_verbatim_citation',
        ),
        evidence_requirements=(
            '已检出声明必须附带稿件逐字引文与段落定位；未检出声明必须标注为 missing_declaration。',
            '引用期刊模板要求时须显式声明 is_official_requirement=False（仅供参考指南）。',
        ),
        prohibited_actions=(
            *_CORE_PROHIBITED_ACTIONS,
            'NEVER classify missing ethics/COI declarations as proven misconduct (未检出声明仅作披露缺口提示，不得定性为伦理违规或造假)',
        ),
        judgment_boundaries=(
            '仅检查稿件与提交材料中透明度及伦理声明的存在性与内部一致性。',
            '不核验 IRB 批文真伪，也不替代机构伦理审查委员会。',
        ),
        fallback_strategy=(
            '当材料为节选或未包含伦理/数据声明章节时，清晰区分“未检出声明”与“明确缺失”，交由作者人工确认。'
        ),
        stage_priority=15,
        parallel_safe=True,
    ),
    'domain_specialist_expert': ExpertContract(
        expert_id='domain_specialist_expert',
        role_name_zh='学科领域专家',
        task_definition=(
            '从学科语境评估结论适用边界与外推合理性：样本人群/临床队列/站点覆盖范围与适用声明的匹配度、'
            '统计显著性与实际/临床意义的区分、跨研究实验条件/人群/方法差异归因，以及领域外推风险。'
        ),
        input_schema=copy.deepcopy(_COMMON_INPUT_SCHEMA),
        output_schema=copy.deepcopy(_COMMON_OUTPUT_SCHEMA),
        allowed_tools=(
            'deep_quality_engine.analyze_claim_strength',
            'cross_paper_network_v2.build_evidence_network_v2',
            'cross_paper_network_v2.classify_cross_paper_conflict',
            'engine.review',
            'jiuwen_rails.verify_verbatim_citation',
        ),
        evidence_requirements=(
            '领域外推与适用边界意见必须锚定稿件的人群、站点、条件与结论逐字引文。',
            '跨研究分歧归因必须显式区分实验条件、样本人群、研究方法与统计口径差异。',
        ),
        prohibited_actions=(
            *_CORE_PROHIBITED_ACTIONS,
            'NEVER invent unpublished external domain consensus (禁止凭空杜撰未提交材料中的领域共识)',
        ),
        judgment_boundaries=(
            '仅评估材料内陈述的学科语境、适用边界与跨研究可比性。',
            '涉及前沿临床决策、生物安全或机制真伪时必须标明 external_specialist_required。',
        ),
        fallback_strategy=(
            '当学科语境、样本人群或适用条件未充分交代时，诚实保留不确定性并要求领域人工专家复核。'
        ),
        stage_priority=25,
        parallel_safe=True,
    ),
    'independent_counter_reviewer': ExpertContract(
        expert_id='independent_counter_reviewer',
        role_name_zh='独立反方审查专家',
        task_definition=(
            '执行五阶段独立反方审查：在不复制正方结论的前提下直接重审原始稿件与原始证据，'
            '系统检验替代解释、实验条件/人群/方法差异、被忽略的边界条件、假阳性风险、反驳或限定性反证，'
            '并严格审计多方意见的证据来源/模型/规则独立性，防止将同源多代理误认为独立共识。'
        ),
        input_schema=copy.deepcopy(_COMMON_INPUT_SCHEMA),
        output_schema=copy.deepcopy(_COMMON_OUTPUT_SCHEMA),
        allowed_tools=(
            'jiuwen_rails.verify_verbatim_citation',
            'cross_paper_network_v2.analyze_evidence_independence',
            'cross_paper_network_v2.classify_cross_paper_conflict',
            'deep_quality_engine.analyze_claim_strength',
            'computed_facts.compute_facts',
            'engine.review',
        ),
        evidence_requirements=(
            '必须直接读取原始稿件与证据包独立形成反方论证，严禁照搬正方专家结论。',
            '必须对所有参与意见执行逐字引文与定位核验，拦截未落地引文（locator_unverified）。',
            '必须执行同源/同模型/同规则独立性审计，不足时强制标注「独立性未充分确认」。',
        ),
        prohibited_actions=(
            *_CORE_PROHIBITED_ACTIONS,
            'NEVER copy proponent verdicts uncritically (禁止照抄正方专家结论)',
            'NEVER count shared-source or same-model agents as independent consensus (禁止将同源或同模型多代理计为独立共识)',
        ),
        judgment_boundaries=(
            '职责是对高风险或结论性判断施加系统性反方压力测试与独立性防伪审计。',
            '无法以确凿证据消解的分歧必须原样保留（disputed_preserved），交由作者或外部专家裁定。',
        ),
        fallback_strategy=(
            '当原始材料不足以证实或证伪主张时，如实输出 insufficient_evidence 或 disputed_preserved，'
            '绝不强行给出单一确定性答案。'
        ),
        stage_priority=90,
        parallel_safe=False,
    ),
}


def get_expert_contracts_v2() -> dict[str, dict[str, Any]]:
    """Return serializable formal contracts for all 7 scientific experts."""
    return {eid: EXPERT_ROLES_V2[eid].to_dict() for eid in EXPERT_IDS_V2}


# ---------------------------------------------------------------------------
# General Helpers
# ---------------------------------------------------------------------------

def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def _sha256_obj(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value).encode('utf-8')).hexdigest()


def _sha256_text(text: str) -> str:
    return hashlib.sha256(str(text or '').encode('utf-8')).hexdigest()


def _safe_loads(raw: str | None, default: Any) -> Any:
    if not raw:
        return copy.deepcopy(default)
    try:
        return json.loads(raw)
    except ValueError:
        return copy.deepcopy(default)


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _extract_paragraphs(document: dict[str, Any] | None) -> list[dict[str, Any]]:
    doc = _as_dict(document)
    manuscript = _as_dict(doc.get('manuscript'))
    paras = _as_list(manuscript.get('paragraphs'))
    return [
        p for p in paras
        if isinstance(p, dict) and isinstance(p.get('id'), str) and p['id'].strip() and isinstance(p.get('text'), str)
    ]


def _extract_papers(document: dict[str, Any] | None, existing_evidence: Any = None) -> list[dict[str, Any]]:
    papers: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    def _add(item: Any) -> None:
        if not isinstance(item, dict):
            return
        if not (item.get('paper_id') or item.get('claim_text') or item.get('research_context') or item.get('result_text')):
            return
        pid = str(item.get('paper_id') or item.get('id') or f'paper_{len(papers) + 1}')
        if pid in seen_ids:
            return
        seen_ids.add(pid)
        cloned = copy.deepcopy(item)
        cloned.setdefault('paper_id', pid)
        papers.append(cloned)

    doc = _as_dict(document)
    for p in _as_list(doc.get('papers')):
        _add(p)

    if isinstance(existing_evidence, dict):
        for p in _as_list(existing_evidence.get('papers')):
            _add(p)
        for item in _as_list(existing_evidence.get('studies')):
            _add(item)
        for item in _as_list(existing_evidence.get('items')):
            _add(item)
    elif isinstance(existing_evidence, list):
        for item in existing_evidence:
            _add(item)
    return papers


def _make_engine_compatible_doc(document: dict[str, Any] | None) -> tuple[dict[str, Any] | None, bool]:
    """Return a validated copy compatible with `engine.review`, plus whether real test_rows exist."""
    doc = _as_dict(document)
    manuscript = _as_dict(doc.get('manuscript'))
    paragraphs = _extract_paragraphs(doc)
    if not paragraphs:
        return None, False

    raw_exp = _as_dict(doc.get('experiment'))
    test_rows = _as_list(raw_exp.get('test_rows'))
    valid_rows = [
        r for r in test_rows
        if isinstance(r, dict)
        and isinstance(r.get('id'), str) and r['id'].strip()
        and type(r.get('y_true')) is int and r['y_true'] in (0, 1)
        and type(r.get('y_pred')) is int and r['y_pred'] in (0, 1)
    ]
    train_ids = [x for x in _as_list(raw_exp.get('train_ids')) if isinstance(x, str) and x.strip()]
    sites = [x for x in _as_list(raw_exp.get('sites')) if isinstance(x, str) and x.strip()]
    scope = manuscript.get('claim_scope')
    if scope not in ('local', 'global', 'unspecified'):
        scope = 'unspecified'

    exp_clean: dict[str, Any] = {
        'train_ids': list(dict.fromkeys(train_ids)),
        'test_rows': valid_rows,
        'sites': sites,
    }
    if type(raw_exp.get('reported_accuracy')) in (int, float) and 0 <= raw_exp['reported_accuracy'] <= 1:
        exp_clean['reported_accuracy'] = raw_exp['reported_accuracy']
        if type(raw_exp.get('reported_accuracy_decimals')) is int and 0 <= raw_exp['reported_accuracy_decimals'] <= 12:
            exp_clean['reported_accuracy_decimals'] = raw_exp['reported_accuracy_decimals']

    refs_clean: list[dict[str, Any]] = []
    seen_ref_ids: set[str] = set()
    for idx, ref in enumerate(_as_list(doc.get('references'))):
        if not isinstance(ref, dict):
            continue
        rid = str(ref.get('id') or f'R{idx + 1}').strip()
        if not rid or rid in seen_ref_ids:
            rid = f'R{idx + 1}_{len(seen_ref_ids) + 1}'
        seen_ref_ids.add(rid)
        r_copy = {'id': rid}
        for field_name in ('title', 'authors', 'doi', 'excerpt', 'paragraph_id', 'access', 'provenance', 'arxiv_id', 'pmcid'):
            val = ref.get(field_name)
            if isinstance(val, str) and val.strip():
                r_copy[field_name] = val
        if type(ref.get('year')) is int:
            r_copy['year'] = ref['year']
        refs_clean.append(r_copy)

    compat: dict[str, Any] = {
        'manuscript': {
            **{k: v for k, v in manuscript.items() if k not in ('paragraphs', 'claim_scope')},
            'title': str(manuscript.get('title') or 'Untitled Manuscript'),
            'claim_scope': scope,
            'paragraphs': [copy.deepcopy(p) for p in paragraphs],
        },
        'experiment': exp_clean,
        'references': refs_clean,
    }
    if isinstance(doc.get('figures'), list):
        compat['figures'] = copy.deepcopy(doc['figures'])
    if isinstance(doc.get('tables'), list):
        compat['tables'] = copy.deepcopy(doc['tables'])
    return compat, bool(valid_rows)


def _select_verbatim_snippet(text: str, preferred_span: str | None = None, max_len: int = 160) -> str:
    """Return an exact contiguous substring of `text` (>= MIN_VERBATIM_QUOTE_CHARS when possible)."""
    if not isinstance(text, str) or not text:
        return ''
    if preferred_span and preferred_span in text and len(preferred_span.strip()) >= MIN_VERBATIM_QUOTE_CHARS:
        return preferred_span
    if len(text) <= max_len:
        return text
    # Prefer cutting at sentence punctuation while preserving exact original substring.
    candidate = text[:max_len]
    for sep in ('。', '. ', '；', '; '):
        pos = candidate.rfind(sep)
        if pos >= max(MIN_VERBATIM_QUOTE_CHARS, 24):
            return text[: pos + len(sep)].rstrip()
    return candidate


def _normalize_budget_v2(budget: dict[str, Any] | None) -> dict[str, Any]:
    raw = budget if isinstance(budget, dict) else {}

    def _int_val(key: str, default: int, low: int = 0, high: int = 500) -> int:
        val = raw.get(key, default)
        if val is None or val == '':
            return default
        if isinstance(val, bool) or not isinstance(val, int):
            raise ValueError(f'budget.{key} 必须为整数。')
        if val < low or val > high:
            raise ValueError(f'budget.{key} 超出允许范围 [{low}, {high}]。')
        return val

    def _float_val(key: str, default: float, low: float = 0.01, high: float = 3600.0) -> float:
        val = raw.get(key, default)
        if val is None or val == '':
            return default
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            raise ValueError(f'budget.{key} 必须为数值。')
        fval = float(val)
        if fval < low or fval > high:
            raise ValueError(f'budget.{key} 超出允许范围 [{low}, {high}]。')
        return fval

    return {
        'max_experts': _int_val('max_experts', DEFAULT_BUDGET_V2['max_experts'], low=1, high=len(EXPERT_IDS_V2)),
        'max_tool_calls': _int_val('max_tool_calls', DEFAULT_BUDGET_V2['max_tool_calls'], low=1, high=500),
        'max_model_calls': _int_val('max_model_calls', DEFAULT_BUDGET_V2['max_model_calls'], low=0, high=200),
        'max_retries': _int_val('max_retries', DEFAULT_BUDGET_V2['max_retries'], low=0, high=5),
        'max_wall_s': _float_val('max_wall_s', DEFAULT_BUDGET_V2['max_wall_s'], low=0.05, high=3600.0),
    }


def _validate_dag_via_registry(steps: list[dict[str, Any]]) -> dict[str, Any]:
    """Validate execution DAG using LunHeng's canonical Kahn DAG validator in ToolCapabilityRegistry."""
    from prototype.tool_registry import ToolCapabilityRegistry

    registry = ToolCapabilityRegistry()
    return registry.validate_dag(steps, check_registered_tools=False)


# ---------------------------------------------------------------------------
# Verbatim Quote & Authority Boundary Verification (jiuwen_rails aligned)
# ---------------------------------------------------------------------------

def _check_authority_violations(text: str) -> list[str]:
    if 'prototype.jiuwen_rails' in sys.modules:
        mod = sys.modules['prototype.jiuwen_rails']
        if hasattr(mod, 'check_authority_boundary'):
            extra = list(mod.check_authority_boundary(text))
            for pattern, reason in _AUTHORITY_VIOLATION_PATTERNS:
                if pattern.search(text) and reason not in extra:
                    extra.append(reason)
            return extra
    if not isinstance(text, str) or not text.strip():
        return []
    return [reason for pattern, reason in _AUTHORITY_VIOLATION_PATTERNS if pattern.search(text)]


def _collect_searchable_corpus(
    document: dict[str, Any] | None,
    *,
    extra_sources: Any = None,
) -> dict[str, Any]:
    """Index actual manuscript paragraphs, tables, figures, references, and supplied paper texts."""
    doc = _as_dict(document)
    paragraphs: dict[str, dict[str, Any]] = {}
    for p in _extract_paragraphs(doc):
        paragraphs[p['id']] = p

    tables: dict[str, str] = {}
    raw_tables = _as_list(doc.get('tables')) + _as_list(_as_dict(doc.get('manuscript')).get('tables'))
    for idx, t in enumerate(raw_tables):
        if isinstance(t, dict):
            tid = str(t.get('id') or t.get('table_id') or f'Table_{idx + 1}')
            parts = [str(t.get('caption') or ''), str(t.get('title') or '')]
            for row in _as_list(t.get('rows')):
                if isinstance(row, dict):
                    parts.append(' '.join(f'{k}: {v}' for k, v in row.items()))
                elif isinstance(row, list):
                    parts.append(' '.join(str(x) for x in row))
                else:
                    parts.append(str(row))
            tables[tid] = ' | '.join(part for part in parts if part)

    figures: dict[str, str] = {}
    for idx, fig in enumerate(_as_list(doc.get('figures'))):
        if isinstance(fig, dict):
            fid = str(fig.get('figure_id') or fig.get('id') or f'FIG-{idx + 1}')
            figures[fid] = ' '.join(
                str(fig.get(k) or '') for k in ('caption', 'title', 'notes', 'figure_number') if fig.get(k)
            )

    references: dict[str, dict[str, Any]] = {}
    for idx, ref in enumerate(_as_list(doc.get('references'))):
        if isinstance(ref, dict):
            rid = str(ref.get('id') or f'R{idx + 1}')
            text_blob = ' '.join(
                str(ref.get(k) or '')
                for k in ('title', 'authors', 'doi', 'excerpt', 'provenance', 'venue', 'arxiv_id', 'pmcid')
                if ref.get(k)
            )
            references[rid] = {'record': ref, 'text': text_blob}

    papers: dict[str, dict[str, Any]] = {}
    for p in _extract_papers(doc, extra_sources):
        pid = str(p.get('paper_id') or '')
        snippets: list[str] = []
        for k in ('title', 'claim_text', 'result_text', 'abstract', 'fulltext_excerpt'):
            if isinstance(p.get(k), str) and p[k].strip():
                snippets.append(p[k])
        for ev in _as_list(p.get('evidences')):
            if isinstance(ev, dict) and isinstance(ev.get('verbatim_snippet'), str):
                snippets.append(ev['verbatim_snippet'])
        for sec in _as_list(p.get('fulltext_sections')):
            if isinstance(sec, dict) and isinstance(sec.get('text'), str):
                snippets.append(sec['text'])
        papers[pid] = {'record': p, 'text': '\n'.join(snippets)}

    return {
        'paragraphs': paragraphs,
        'tables': tables,
        'figures': figures,
        'references': references,
        'papers': papers,
    }


def _find_verbatim_span_nfkc(haystack: str, needle: str) -> tuple[int, int, bool] | None:
    """Find contiguous verbatim match with Unicode NFKC ligature equivalence & exact original span mapping (EA-12).

    Returns `(start, end, nfkc_normalized)` into `haystack`, or `None` if no exact/NFKC-equivalent span exists.
    Zero tolerance for fabricated, missing, or altered words/numbers.
    """
    if not haystack or not needle:
        return None
    idx = haystack.find(needle)
    if idx >= 0:
        return idx, idx + len(needle), False

    needle_norm = unicodedata.normalize('NFKC', needle)
    if not needle_norm:
        return None

    norm_chars: list[str] = []
    norm_to_orig: list[int] = []
    for orig_i, ch in enumerate(haystack):
        decomp = unicodedata.normalize('NFKC', ch)
        for nc in decomp:
            norm_chars.append(nc)
            norm_to_orig.append(orig_i)
    hay_norm = ''.join(norm_chars)

    search_from = 0
    n_len = len(needle_norm)
    while True:
        pos = hay_norm.find(needle_norm, search_from)
        if pos < 0:
            return None
        orig_start = norm_to_orig[pos]
        orig_end = norm_to_orig[pos + n_len - 1] + 1
        if unicodedata.normalize('NFKC', haystack[orig_start:orig_end]) == needle_norm:
            return orig_start, orig_end, True
        search_from = pos + 1


def verify_verbatim_quote_v2(
    document: dict[str, Any] | None,
    quote: str,
    locator: dict[str, Any] | str | None = None,
    *,
    extra_sources: Any = None,
    provenance: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Verify that `quote` is an exact contiguous substring in the actual document/evidence.

    Delegates to `prototype.jiuwen_rails.verify_verbatim_citation` when already loaded
    for paragraph quotes and enforces exact matching (plus Unicode NFKC typographic ligature
    equivalence with exact original character-span mapping) across paragraphs, tables, figures,
    references, and supplied raw paper texts. Fabricated paragraph IDs, page numbers, or
    paraphrased/invented quotes are strictly rejected as `locator_unverified`.
    """
    q_str = str(quote or '')
    loc_dict = locator if isinstance(locator, dict) else ({'paragraph_id': locator} if isinstance(locator, str) and locator.strip() else {})
    target_pid = str(loc_dict.get('paragraph_id') or '').strip()
    claimed_page = loc_dict.get('page')
    target_ref_id = str(loc_dict.get('reference_id') or '').strip()
    target_fig_id = str(loc_dict.get('figure_id') or '').strip()
    target_table_id = str(loc_dict.get('table_id') or '').strip()
    target_paper_id = str(loc_dict.get('paper_id') or '').strip()

    if len(q_str.strip()) < MIN_VERBATIM_QUOTE_CHARS:
        return {
            'verified': False,
            'quote': q_str,
            'locator': loc_dict,
            'reason_code': 'quote_too_short',
            'locator_status': 'locator_unverified',
            'reason': f'逐字引文长度不足 {MIN_VERBATIM_QUOTE_CHARS} 个字符。',
        }

    corpus = _collect_searchable_corpus(document, extra_sources=extra_sources)
    paragraphs = corpus['paragraphs']

    # 1. Explicit paragraph locator verification (strictly rejects nonexistent paragraph or mismatched page)
    if target_pid:
        if target_pid in paragraphs:
            para = paragraphs[target_pid]
            if claimed_page is not None:
                actual_page = para.get('page')
                if actual_page is None or str(actual_page) != str(claimed_page):
                    return {
                        'verified': False,
                        'quote': q_str,
                        'locator': loc_dict,
                        'reason_code': 'fabricated_or_mismatched_page',
                        'locator_status': 'locator_unverified',
                        'reason': f'声称页码 page={claimed_page} 在段落 {target_pid} 中不存在或不匹配（实际 page={actual_page}）。',
                    }
            # Delegate to jiuwen_rails if loaded; apply NFKC ligature fallback ONLY on span_unbound.
            text = para.get('text') or ''
            if 'prototype.jiuwen_rails' in sys.modules and isinstance(document, dict):
                rail_res = sys.modules['prototype.jiuwen_rails'].verify_verbatim_citation(
                    document, target_pid, q_str, provenance=provenance
                )
                if rail_res.get('verified'):
                    return {
                        **rail_res,
                        'locator': {'paragraph_id': target_pid, **{k: v for k, v in loc_dict.items() if k != 'paragraph_id'}},
                        'locator_status': 'verified_verbatim',
                        'source_kind': 'manuscript_paragraph',
                    }
                if rail_res.get('reason_code') == 'span_unbound':
                    nfkc_hit = _find_verbatim_span_nfkc(text, q_str)
                    if nfkc_hit is not None:
                        s_i, e_i, used_nfkc = nfkc_hit
                        return {
                            'verified': True,
                            'quote': q_str,
                            'paragraph_id': target_pid,
                            'start': s_i,
                            'end': e_i,
                            'nfkc_normalized': used_nfkc,
                            'locator': {'paragraph_id': target_pid, **{k: v for k, v in loc_dict.items() if k != 'paragraph_id'}, **({'page': para['page']} if para.get('page') is not None and 'page' not in loc_dict else {})},
                            'reason_code': 'verified_verbatim',
                            'locator_status': 'verified_verbatim',
                            'source_kind': 'manuscript_paragraph',
                        }
                return {
                    **rail_res,
                    'locator': loc_dict,
                    'locator_status': 'locator_unverified',
                }
            hit = _find_verbatim_span_nfkc(text, q_str)
            if hit is not None:
                s_i, e_i, used_nfkc = hit
                return {
                    'verified': True,
                    'quote': q_str,
                    'paragraph_id': target_pid,
                    'start': s_i,
                    'end': e_i,
                    'nfkc_normalized': used_nfkc,
                    'locator': {'paragraph_id': target_pid, **({'page': para['page']} if para.get('page') is not None else {})},
                    'reason_code': 'verified_verbatim',
                    'locator_status': 'verified_verbatim',
                    'source_kind': 'manuscript_paragraph',
                }
            return {
                'verified': False,
                'quote': q_str,
                'paragraph_id': target_pid,
                'locator': loc_dict,
                'reason_code': 'span_unbound',
                'locator_status': 'locator_unverified',
                'reason': f'引文未在段落 {target_pid} 中逐字连续出现，已被逐字证据核验拦截。',
            }
        # If target_paper_id is also provided (cross-paper evidence snippet with paper paragraph_id), check that paper!
        if target_paper_id and target_paper_id in corpus['papers']:
            ptext = corpus['papers'][target_paper_id]['text']
            hit = _find_verbatim_span_nfkc(ptext, q_str)
            if hit is not None and claimed_page is None:
                s_i, e_i, used_nfkc = hit
                return {
                    'verified': True,
                    'quote': q_str,
                    'paper_id': target_paper_id,
                    'paragraph_id': target_pid,
                    'start': s_i,
                    'end': e_i,
                    'nfkc_normalized': used_nfkc,
                    'locator': {'paper_id': target_paper_id, 'paragraph_id': target_pid},
                    'reason_code': 'verified_verbatim',
                    'locator_status': 'verified_verbatim',
                    'source_kind': 'cross_paper_evidence',
                }
        return {
            'verified': False,
            'quote': q_str,
            'paragraph_id': target_pid,
            'locator': loc_dict,
            'reason_code': 'unknown_paragraph',
            'locator_status': 'locator_unverified',
            'reason': f'引用的段落编号 {target_pid} 不存在于当前稿件中。',
        }

    # 2. Explicit reference / figure / table / paper locator
    if target_ref_id:
        ref_entry = corpus['references'].get(target_ref_id)
        if not ref_entry:
            return {
                'verified': False,
                'quote': q_str,
                'locator': loc_dict,
                'reason_code': 'unknown_reference',
                'locator_status': 'locator_unverified',
                'reason': f'引用的参考文献编号 {target_ref_id} 不存在。',
            }
        if claimed_page is not None and str(ref_entry['record'].get('page') or '') != str(claimed_page):
            return {
                'verified': False,
                'quote': q_str,
                'locator': loc_dict,
                'reason_code': 'fabricated_or_mismatched_page',
                'locator_status': 'locator_unverified',
                'reason': f'参考文献 {target_ref_id} 未记录页码 page={claimed_page}。',
            }
        hit = _find_verbatim_span_nfkc(ref_entry['text'], q_str)
        if hit is not None:
            s_i, e_i, used_nfkc = hit
            return {
                'verified': True,
                'quote': q_str,
                'reference_id': target_ref_id,
                'start': s_i,
                'end': e_i,
                'nfkc_normalized': used_nfkc,
                'locator': {'reference_id': target_ref_id},
                'reason_code': 'verified_verbatim',
                'locator_status': 'verified_verbatim',
                'source_kind': 'reference_metadata',
            }
        return {
            'verified': False,
            'quote': q_str,
            'locator': loc_dict,
            'reason_code': 'span_unbound',
            'locator_status': 'locator_unverified',
            'reason': f'引文未在参考文献 {target_ref_id} 中逐字出现。',
        }

    if target_fig_id:
        fig_text = corpus['figures'].get(target_fig_id, '')
        if not fig_text:
            return {
                'verified': False,
                'quote': q_str,
                'locator': loc_dict,
                'reason_code': 'unknown_figure',
                'locator_status': 'locator_unverified',
                'reason': f'图表 {target_fig_id} 不存在或无图注文本。',
            }
        hit = _find_verbatim_span_nfkc(fig_text, q_str)
        if hit is not None:
            s_i, e_i, used_nfkc = hit
            return {
                'verified': True,
                'quote': q_str,
                'figure_id': target_fig_id,
                'start': s_i,
                'end': e_i,
                'nfkc_normalized': used_nfkc,
                'locator': {'figure_id': target_fig_id},
                'reason_code': 'verified_verbatim',
                'locator_status': 'verified_verbatim',
                'source_kind': 'figure_caption',
            }
        return {
            'verified': False,
            'quote': q_str,
            'locator': loc_dict,
            'reason_code': 'span_unbound',
            'locator_status': 'locator_unverified',
            'reason': f'引文未在图表 {target_fig_id} 图注中逐字出现。',
        }

    if target_table_id:
        tab_text = corpus['tables'].get(target_table_id, '')
        hit = _find_verbatim_span_nfkc(tab_text, q_str) if tab_text else None
        if hit is not None:
            s_i, e_i, used_nfkc = hit
            return {
                'verified': True,
                'quote': q_str,
                'table_id': target_table_id,
                'start': s_i,
                'end': e_i,
                'nfkc_normalized': used_nfkc,
                'locator': {'table_id': target_table_id},
                'reason_code': 'verified_verbatim',
                'locator_status': 'verified_verbatim',
                'source_kind': 'table_content',
            }
        return {
            'verified': False,
            'quote': q_str,
            'locator': loc_dict,
            'reason_code': 'span_unbound',
            'locator_status': 'locator_unverified',
            'reason': f'引文未在表格 {target_table_id} 中逐字出现。',
        }

    if target_paper_id:
        pentry = corpus['papers'].get(target_paper_id)
        if pentry and claimed_page is None:
            hit = _find_verbatim_span_nfkc(pentry['text'], q_str)
            if hit is not None:
                s_i, e_i, used_nfkc = hit
                return {
                    'verified': True,
                    'quote': q_str,
                    'paper_id': target_paper_id,
                    'start': s_i,
                    'end': e_i,
                    'nfkc_normalized': used_nfkc,
                    'locator': {'paper_id': target_paper_id},
                    'reason_code': 'verified_verbatim',
                    'locator_status': 'verified_verbatim',
                    'source_kind': 'cross_paper_evidence',
                }
        return {
            'verified': False,
            'quote': q_str,
            'locator': loc_dict,
            'reason_code': 'span_unbound',
            'locator_status': 'locator_unverified',
            'reason': f'引文未在文献 {target_paper_id} 原始证据中逐字出现。',
        }

    # 3. Unscoped quote: search across real manuscript paragraphs, tables, figures, references, papers.
    # Reject if a page number was asserted without matching any paragraph's page metadata.
    for pid, para in paragraphs.items():
        text = para.get('text') or ''
        hit = _find_verbatim_span_nfkc(text, q_str)
        if hit is not None:
            s_i, e_i, used_nfkc = hit
            if claimed_page is not None and str(para.get('page')) != str(claimed_page):
                return {
                    'verified': False,
                    'quote': q_str,
                    'locator': loc_dict,
                    'reason_code': 'fabricated_or_mismatched_page',
                    'locator_status': 'locator_unverified',
                    'reason': f'引文出现在 {pid}，但声称页码 page={claimed_page} 与真实页码 page={para.get("page")} 不符。',
                }
            return {
                'verified': True,
                'quote': q_str,
                'paragraph_id': pid,
                'start': s_i,
                'end': e_i,
                'nfkc_normalized': used_nfkc,
                'locator': {'paragraph_id': pid, **({'page': para['page']} if para.get('page') is not None else {})},
                'reason_code': 'verified_verbatim',
                'locator_status': 'verified_verbatim',
                'source_kind': 'manuscript_paragraph',
            }

    if claimed_page is not None:
        return {
            'verified': False,
            'quote': q_str,
            'locator': loc_dict,
            'reason_code': 'fabricated_or_mismatched_page',
            'locator_status': 'locator_unverified',
            'reason': f'声称页码 page={claimed_page} 未能在稿件任何段落中定位。',
        }

    for tid, ttext in corpus['tables'].items():
        hit = _find_verbatim_span_nfkc(ttext, q_str)
        if hit is not None:
            s_i, e_i, used_nfkc = hit
            return {
                'verified': True,
                'quote': q_str,
                'table_id': tid,
                'start': s_i,
                'end': e_i,
                'nfkc_normalized': used_nfkc,
                'locator': {'table_id': tid},
                'reason_code': 'verified_verbatim',
                'locator_status': 'verified_verbatim',
                'source_kind': 'table_content',
            }

    for fid, ftext in corpus['figures'].items():
        hit = _find_verbatim_span_nfkc(ftext, q_str)
        if hit is not None:
            s_i, e_i, used_nfkc = hit
            return {
                'verified': True,
                'quote': q_str,
                'figure_id': fid,
                'start': s_i,
                'end': e_i,
                'nfkc_normalized': used_nfkc,
                'locator': {'figure_id': fid},
                'reason_code': 'verified_verbatim',
                'locator_status': 'verified_verbatim',
                'source_kind': 'figure_caption',
            }

    for rid, rentry in corpus['references'].items():
        hit = _find_verbatim_span_nfkc(rentry['text'], q_str)
        if hit is not None:
            s_i, e_i, used_nfkc = hit
            return {
                'verified': True,
                'quote': q_str,
                'reference_id': rid,
                'start': s_i,
                'end': e_i,
                'nfkc_normalized': used_nfkc,
                'locator': {'reference_id': rid},
                'reason_code': 'verified_verbatim',
                'locator_status': 'verified_verbatim',
                'source_kind': 'reference_metadata',
            }

    for paper_id, pentry in corpus['papers'].items():
        hit = _find_verbatim_span_nfkc(pentry['text'], q_str)
        if hit is not None:
            s_i, e_i, used_nfkc = hit
            return {
                'verified': True,
                'quote': q_str,
                'paper_id': paper_id,
                'start': s_i,
                'end': e_i,
                'nfkc_normalized': used_nfkc,
                'locator': {'paper_id': paper_id},
                'reason_code': 'verified_verbatim',
                'locator_status': 'verified_verbatim',
                'source_kind': 'cross_paper_evidence',
            }

    return {
        'verified': False,
        'quote': q_str,
        'locator': loc_dict,
        'reason_code': 'span_unbound',
        'locator_status': 'locator_unverified',
        'reason': '引文未在稿件正文、表格、图表、参考文献或已提交证据中逐字出现，已拒绝采纳。',
    }


def validate_expert_output_v2(
    output: dict[str, Any],
    document: dict[str, Any] | None = None,
    *,
    extra_sources: Any = None,
    provenance: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Validate an expert output against the strict 13-field evidence-driven contract.

    Checks all 13 required fields, authority boundaries, verbatim quote grounding, and
    evidence locator existence. Any unverified/fabricated quote is stripped from
    `sanitized_output['direct_quotes']`, quarantined in `quarantined_quotes`, and flagged
    with `verbatim_verification_failed=True` & `locator_unverified`.
    """
    if not isinstance(output, dict):
        return {
            'valid': False,
            'schema_valid': False,
            'verbatim_valid': False,
            'verbatim_verification_failed': True,
            'missing_fields': list(REQUIRED_EXPERT_OUTPUT_FIELDS),
            'type_errors': ['expert output must be a JSON object'],
            'authority_violations': [],
            'verified_quotes_count': 0,
            'quarantined_quotes': [],
            'unverified_locators': [],
            'sanitized_output': None,
        }

    missing_fields = [f for f in REQUIRED_EXPERT_OUTPUT_FIELDS if f not in output]
    type_errors: list[str] = []

    str_fields = ('task_id', 'expert_id', 'expert_role', 'uncertainty', 'recommended_action')
    list_fields = (
        'source_evidence',
        'direct_quotes',
        'evidence_locations',
        'supporting_arguments',
        'counterarguments',
        'limitations',
    )
    for sf in str_fields:
        if sf in output and (not isinstance(output[sf], str) or (sf in ('task_id', 'expert_id', 'expert_role') and not output[sf].strip())):
            type_errors.append(f'{sf} 必须为非空字符串')
    for lf in list_fields:
        if lf in output and not isinstance(output[lf], list):
            type_errors.append(f'{lf} 必须为数组')
    if 'confidence' in output:
        conf = output['confidence']
        if isinstance(conf, bool) or not isinstance(conf, (int, float)) or not (0.0 <= float(conf) <= 1.0):
            type_errors.append('confidence 必须为 [0.0, 1.0] 范围内的数值')
    if 'requires_human_review' in output and not isinstance(output['requires_human_review'], bool):
        type_errors.append('requires_human_review 必须为布尔值')

    # Authority boundary checks across prose fields
    prose_chunks: list[str] = []
    for key in ('uncertainty', 'recommended_action'):
        if isinstance(output.get(key), str):
            prose_chunks.append(output[key])
    for key in ('supporting_arguments', 'counterarguments', 'limitations'):
        for item in _as_list(output.get(key)):
            if isinstance(item, str):
                prose_chunks.append(item)
    authority_violations = _check_authority_violations('\n'.join(prose_chunks))

    sanitized = copy.deepcopy(output)
    verified_quotes: list[dict[str, Any]] = []
    quarantined_quotes: list[dict[str, Any]] = []
    unverified_locators: list[dict[str, Any]] = []

    corpus = _collect_searchable_corpus(document, extra_sources=extra_sources)
    has_grounding_material = bool(
        corpus['paragraphs'] or corpus['tables'] or corpus['figures'] or corpus['references'] or corpus['papers']
    )

    for raw_q in _as_list(output.get('direct_quotes')):
        if isinstance(raw_q, str):
            q_text = raw_q
            q_loc: dict[str, Any] = {}
        elif isinstance(raw_q, dict):
            q_text = str(raw_q.get('quote') or raw_q.get('text') or '')
            q_loc = {
                k: raw_q[k]
                for k in ('paragraph_id', 'page', 'reference_id', 'figure_id', 'table_id', 'paper_id')
                if raw_q.get(k) is not None and str(raw_q.get(k)).strip() != ''
            }
            if isinstance(raw_q.get('locator'), dict):
                q_loc = {**raw_q['locator'], **q_loc}
        else:
            quarantined_quotes.append({
                'quote': str(raw_q),
                'verified': False,
                'reason_code': 'invalid_quote_entry',
                'locator_status': 'locator_unverified',
                'reason': '引文条目结构无效，已被隔离。',
            })
            continue

        if has_grounding_material or document is not None:
            vres = verify_verbatim_quote_v2(
                document,
                q_text,
                q_loc,
                extra_sources=extra_sources,
                provenance=provenance,
            )
            if vres.get('verified'):
                verified_quotes.append({
                    'quote': vres['quote'],
                    'locator': vres.get('locator', q_loc),
                    'verified': True,
                    'locator_status': 'verified_verbatim',
                    'source_kind': vres.get('source_kind', 'manuscript_paragraph'),
                    **({'start': vres['start'], 'end': vres['end']} if 'start' in vres else {}),
                })
            else:
                quarantined_quotes.append(vres)
        else:
            quarantined_quotes.append({
                'quote': q_text,
                'locator': q_loc,
                'verified': False,
                'reason_code': 'no_grounding_document',
                'locator_status': 'locator_unverified',
                'reason': '未提供可供逐字核验的原始稿件或证据文本，引文无法确认。',
            })

    # Validate explicit evidence_locations against real document coordinates
    verified_locations: list[dict[str, Any]] = []
    for raw_loc in _as_list(output.get('evidence_locations')):
        if not isinstance(raw_loc, dict):
            unverified_locators.append({
                'locator': raw_loc,
                'locator_status': 'locator_unverified',
                'reason': 'evidence_location 必须为对象',
            })
            continue
        pid = str(raw_loc.get('paragraph_id') or '').strip()
        rid = str(raw_loc.get('reference_id') or '').strip()
        fid = str(raw_loc.get('figure_id') or '').strip()
        paper_id = str(raw_loc.get('paper_id') or '').strip()
        claimed_page = raw_loc.get('page')

        loc_ok = True
        reason = ''
        if document is not None or has_grounding_material:
            if pid and pid not in corpus['paragraphs']:
                if not (paper_id and paper_id in corpus['papers']):
                    loc_ok = False
                    reason = f'段落编号 {pid} 不存在于稿件中'
            elif pid and pid in corpus['paragraphs'] and claimed_page is not None:
                if str(corpus['paragraphs'][pid].get('page')) != str(claimed_page):
                    loc_ok = False
                    reason = f'段落 {pid} 不存在声称页码 page={claimed_page}'
            elif rid and rid not in corpus['references']:
                loc_ok = False
                reason = f'参考文献编号 {rid} 不存在'
            elif fid and fid not in corpus['figures'] and not any(fid in p.get('text', '') for p in corpus['paragraphs'].values()):
                loc_ok = False
                reason = f'图表编号 {fid} 未在稿件中检出'
            elif claimed_page is not None and not pid:
                if not any(str(p.get('page')) == str(claimed_page) for p in corpus['paragraphs'].values()):
                    loc_ok = False
                    reason = f'声称页码 page={claimed_page} 在稿件中不存在'
        if loc_ok:
            verified_locations.append({**raw_loc, 'locator_status': 'verified'})
        else:
            unverified_locators.append({
                'locator': raw_loc,
                'locator_status': 'locator_unverified',
                'reason': reason,
            })

    verbatim_failed = bool(quarantined_quotes or unverified_locators)
    sanitized['direct_quotes'] = verified_quotes
    sanitized['evidence_locations'] = verified_locations
    if quarantined_quotes:
        sanitized['quarantined_quotes'] = quarantined_quotes
    if unverified_locators:
        sanitized['unverified_locators'] = unverified_locators

    validation_flags: list[str] = list(_as_list(sanitized.get('validation_flags')))
    if verbatim_failed:
        if 'verbatim_verification_failed' not in validation_flags:
            validation_flags.append('verbatim_verification_failed')
        if 'locator_unverified' not in validation_flags:
            validation_flags.append('locator_unverified')
        sanitized['requires_human_review'] = True
        if isinstance(sanitized.get('confidence'), (int, float)) and not isinstance(sanitized['confidence'], bool):
            sanitized['confidence'] = round(min(float(sanitized['confidence']), 0.35), 3)
        lim = list(_as_list(sanitized.get('limitations')))
        msg = f'逐字核验拦截了 {len(quarantined_quotes)} 条未落地引文及 {len(unverified_locators)} 条无效定位（locator_unverified）。'
        if msg not in lim:
            lim.append(msg)
        sanitized['limitations'] = lim
    if authority_violations:
        if 'authority_boundary_violation' not in validation_flags:
            validation_flags.append('authority_boundary_violation')
        sanitized['requires_human_review'] = True

    sanitized['validation_flags'] = validation_flags
    sanitized['verbatim_verification_failed'] = verbatim_failed

    schema_valid = not missing_fields and not type_errors
    valid = schema_valid and not verbatim_failed and not authority_violations
    return {
        'valid': valid,
        'schema_valid': schema_valid,
        'verbatim_valid': not verbatim_failed,
        'verbatim_verification_failed': verbatim_failed,
        'missing_fields': missing_fields,
        'type_errors': type_errors,
        'authority_violations': authority_violations,
        'verified_quotes_count': len(verified_quotes),
        'quarantined_quotes': quarantined_quotes,
        'unverified_locators': unverified_locators,
        'sanitized_output': sanitized,
    }


# ---------------------------------------------------------------------------
# Dynamic Expert Router (DynamicExpertRouter / route_experts_v2)
# ---------------------------------------------------------------------------

_ROUTING_PATTERNS: dict[str, re.Pattern[str]] = {
    'research_design_expert': re.compile(
        r'(研究设计|实验设计|对照|随机化|盲法|混杂|因果|数据泄漏|数据集划分|消融|可复现|观察性|队列研究|实验协议|'
        r'\b(?:research\s+design|study\s+design|experimental\s+design|control\s+group|randomiz\w*|'
        r'confound\w*|causal\w*|leakage|data\s+split|ablation|reproducib\w*|observational|rct|protocol)\b)',
        re.I,
    ),
    'statistical_methodology_expert': re.compile(
        r'(统计|p\s*值|置信区间|标准误|标准差|样本量|复算|准确率|混淆矩阵|显著性|效应量|方差|回归|检验|'
        r'\b(?:stat(?:istic\w*)?|p[- ]?value|confidence\s+interval|\bci\b|\bsd\b|\bse\b|sample\s+size|'
        r'recomput\w*|accuracy|confusion\s+matrix|significan\w*|effect\s+size|anova|regression|power\s+analysis)\b)',
        re.I,
    ),
    'literature_citation_expert': re.compile(
        r'(文献|引文|参考文献|引用|跨论文|荟萃分析|元分析|前人研究|版本漂移|同源|独立性|doi|arxiv|pmc|'
        r'\b(?:literature|citation\w*|reference\w*|cross[- ]?paper|meta[- ]?analysis|prior\s+(?:work|art)|'
        r'version\s+shift|shared[- ]?source|source\s+independence|doi|arxiv|pmcid|crossref|openalex)\b)',
        re.I,
    ),
    'data_figure_expert': re.compile(
        r'(图表|插图|柱状图|折线图|散点图|箱线图|热力图|森林图|生存曲线|双坐标|显微|图像|表格|图文一致|多模态|'
        r'\b(?:figure\w*|fig\.?\s*\d+|chart\w*|plot\w*|bar\s+chart|line\s+chart|scatter|boxplot|heatmap|'
        r'forest\s+plot|kaplan[- ]?meier|dual[- ]?axis|microscop\w*|table\s*\d+|multimodal|ocr|visual)\b)',
        re.I,
    ),
    'ethics_transparency_expert': re.compile(
        r'(伦理|知情同意|利益冲突|资助|基金|数据可用性|代码可用性|开源|作者贡献|透明度|合规|隐私|匿名|'
        r'\b(?:ethic\w*|irb|informed\s+consent|conflict\s+of\s+interest|\bcoi\b|funding|data\s+availability|'
        r'code\s+availability|credit|authorship|transparen\w*|compliance|privacy|reporting\s+summary)\b)',
        re.I,
    ),
    'domain_specialist_expert': re.compile(
        r'(领域|临床|医学|生物|泛化|外推|适用范围|外部效度|人群|机制|实际意义|边界条件|学科|跨学科|跨领域|'
        r'\b(?:domain|clinical|biomedical|medicine|biology|generaliz\w*|extrapolat\w*|external\s+validity|'
        r'applicability|population|mechanism|practical\s+significance|boundary\s+condition|specialist|cross[- ]?domain)\b)',
        re.I,
    ),
}

_COUNTER_TRIGGER_PATTERN = re.compile(
    r'(反方|反证|争议|(?<!利益)冲突|分歧|矛盾|正方|反驳|独立性|同源|同模型|伪独立|假阳性|高风险|临床决策|因果宣称|质疑|'
    r'\b(?:counter[- ]?review|counter[- ]?evidence|dispute\w*|conflict(?!\s+of\s+interest)\w*|contradict\w*|pro\s+vs\s+con|'
    r'proponent|refut\w*|independen\w*|shared[- ]?source|same[- ]?model|false\s+positive|high[- ]?risk|'
    r'clinical\s+recommendation|causal\s+claim|overclaim|skeptic\w*)\b)',
    re.I,
)

_SINGLE_SCOPE_FOCUS_PATTERN = re.compile(
    r'(仅|只需|只要|单独|专门|聚焦|只核查|只检查|\b(?:only|solely|exclusively|just\s+check|single[- ]?focus)\b)',
    re.I,
)

_EXPERT_PRIORITY_ORDER: tuple[str, ...] = (
    'research_design_expert',
    'statistical_methodology_expert',
    'data_figure_expert',
    'literature_citation_expert',
    'ethics_transparency_expert',
    'domain_specialist_expert',
    'independent_counter_reviewer',
)


class DynamicExpertRouter:
    """Task-, evidence-, risk-, and budget-aware dynamic scientific expert router."""

    def __init__(self, contracts: dict[str, ExpertContract] | None = None):
        self.contracts = contracts or EXPERT_ROLES_V2

    def route(
        self,
        *,
        research_question: str = '',
        issue: str = '',
        document: dict[str, Any] | None = None,
        discipline: str = 'general',
        study_type: str = 'unspecified',
        existing_evidence: Any = None,
        risk_level: str = 'medium',
        budget: dict[str, Any] | None = None,
        prior_expert_results: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        risk = str(risk_level or 'medium').strip().lower()
        if risk not in RISK_LEVELS_V2:
            raise ValueError(f'risk_level 必须为 {RISK_LEVELS_V2} 之一，收到：{risk_level}')

        budget_norm = _normalize_budget_v2(budget)
        disc = str(discipline or 'general').strip()
        stype = str(study_type or 'unspecified').strip().lower()
        query_text = ' '.join(x.strip() for x in (str(research_question or ''), str(issue or '')) if x and x.strip())
        doc = _as_dict(document)
        paragraphs = _extract_paragraphs(doc)
        doc_text = '\n'.join(p.get('text', '') for p in paragraphs)
        papers = _extract_papers(doc, existing_evidence)
        refs = _as_list(doc.get('references'))
        figs = _as_list(doc.get('figures'))
        exp = _as_dict(doc.get('experiment'))
        prior_list = [p for p in _as_list(prior_expert_results) if isinstance(p, dict)]

        strict_single_focus = bool(_SINGLE_SCOPE_FOCUS_PATTERN.search(query_text))

        # 1. Score each of the 6 primary experts purely from query, study metadata & document structure.
        primary_scores: dict[str, int] = {}
        primary_reasons: dict[str, list[str]] = {}

        def _add_signal(eid: str, pts: int, reason: str) -> None:
            primary_scores[eid] = primary_scores.get(eid, 0) + pts
            primary_reasons.setdefault(eid, []).append(reason)

        # Query-driven semantic signals (highest priority)
        query_matched_experts: set[str] = set()
        for eid, pattern in _ROUTING_PATTERNS.items():
            hits = pattern.findall(query_text)
            if hits:
                query_matched_experts.add(eid)
                _add_signal(eid, 10 + min(4, len(hits)), f'研究问题/核查议题直接命中 {self.contracts[eid].role_name_zh} 关键信号')

        # Document & study-type structural signals (suppressed if caller explicitly asked for single-scope focus on 1 expert)
        if not (strict_single_focus and len(query_matched_experts) == 1):
            if exp.get('test_rows') or exp.get('reported_accuracy') is not None:
                _add_signal('statistical_methodology_expert', 6, '材料包含实验逐行测试记录或报告准确率，需要统计复算')
            if exp.get('train_ids') or stype in ('rct', 'observational', 'cohort', 'quasi_experimental', 'ablation', 'ml_experiment'):
                _add_signal('research_design_expert', 6, f'研究类型（{stype}）或训练/测试划分信息触发研究设计核查')
            if refs or papers:
                _add_signal('literature_citation_expert', 6, f'材料包含 {len(refs)} 条参考文献及 {len(papers)} 篇跨论文证据')
            if figs or _as_list(doc.get('tables')) or _as_list(_as_dict(doc.get('manuscript')).get('tables')):
                _add_signal('data_figure_expert', 6, f'材料包含 {len(figs)} 幅科学图表或结构化表格，需要图文/表文一致性核查')
            if re.search(r'(ethics|irb|consent|conflict\s+of\s+interest|data\s+availability|伦理|知情同意|利益冲突|数据可用性)', doc_text, re.I):
                if 'ethics_transparency_expert' in query_matched_experts or risk in ('high', 'critical'):
                    _add_signal('ethics_transparency_expert', 4, '稿件涉及伦理/透明度声明且属高风险或显式核查范围')
            if disc.lower() not in ('', 'general', 'unspecified') and (
                risk in ('high', 'critical')
                or len(papers) >= 2
                or _as_dict(doc.get('manuscript')).get('claim_scope') == 'global'
                or 'domain_specialist_expert' in query_matched_experts
            ):
                _add_signal('domain_specialist_expert', 5, f'学科领域（{disc}）存在外推范围、跨研究对比或高风险结论边界核查需求')

        # If nothing matched (e.g. generic question or empty stub), select minimal baseline expert rather than all 7!
        if not primary_scores:
            if paragraphs:
                _add_signal('research_design_expert', 4, '通用稿件核查默认从研究设计与证据结构切入（未盲目全选 7 位专家）')
            else:
                _add_signal('research_design_expert', 4, '输入材料极少，先由研究设计专家执行最小化证据充分性诊断')

        # If caller explicitly asked for single-scope focus and exactly 1 primary matched query, keep only that one.
        if strict_single_focus and len(query_matched_experts) == 1:
            only_eid = next(iter(query_matched_experts))
            primary_scores = {only_eid: primary_scores[only_eid]}
            primary_reasons = {only_eid: primary_reasons[only_eid]}

        # 2. Decide whether independent_counter_reviewer should be triggered at routing time.
        counter_reasons: list[str] = []
        if risk in ('high', 'critical'):
            counter_reasons.append(f'风险等级为 {risk}，按规则自动触发独立反方审查')
        if _COUNTER_TRIGGER_PATTERN.search(query_text):
            counter_reasons.append('任务议题涉及反方检验、观点冲突、来源独立性或高影响结论')
        if len(papers) >= 2:
            counter_reasons.append(f'存在 {len(papers)} 篇跨论文证据，需独立核验冲突归因与证据独立性')
        if len(prior_list) >= 2:
            counter_reasons.append(f'已有 {len(prior_list)} 份前置专家/模型意见，需执行独立性防伪与反方交叉核验')
        elif any(bool(p.get('requires_human_review')) or float(p.get('confidence', 1.0)) < 0.6 for p in prior_list):
            counter_reasons.append('前置专家结果存在高不确定性或需人工复核警示')
        if _as_dict(doc.get('manuscript')).get('claim_scope') == 'global' and risk != 'low':
            counter_reasons.append('稿件声明普遍适用范围（claim_scope=global），需反方检验外推边界')

        # Strict single-focus low-risk tasks do NOT blindly trigger counter-review unless explicit counter cues/high risk exist
        if strict_single_focus and risk == 'low' and not _COUNTER_TRIGGER_PATTERN.search(query_text) and len(prior_list) < 2:
            counter_reasons = []

        counter_wanted = bool(counter_reasons)

        # 3. Apply budget.max_experts cleanly without ever exceeding ceiling.
        ranked_primary = sorted(
            primary_scores.keys(),
            key=lambda e: (-primary_scores[e], _EXPERT_PRIORITY_ORDER.index(e)),
        )

        max_experts = budget_norm['max_experts']
        counter_triggered = False
        trimmed_by_budget: list[str] = []

        if counter_wanted and max_experts >= 2:
            primary_cap = max_experts - 1
            selected_primary = ranked_primary[:primary_cap]
            trimmed_by_budget = ranked_primary[primary_cap:]
            counter_triggered = True
        elif counter_wanted and max_experts == 1:
            # Budget allows only 1 expert: if query explicitly targets counter-review/independence with prior opinions, pick counter reviewer; else keep top primary and note counter-review blocked by budget.
            if _COUNTER_TRIGGER_PATTERN.search(query_text) and prior_list:
                selected_primary = []
                trimmed_by_budget = list(ranked_primary)
                counter_triggered = True
            else:
                selected_primary = ranked_primary[:1]
                trimmed_by_budget = ranked_primary[1:]
                counter_triggered = False
        else:
            selected_primary = ranked_primary[:max_experts]
            trimmed_by_budget = ranked_primary[max_experts:]

        selected_experts: list[str] = list(selected_primary)
        if counter_triggered:
            selected_experts.append('independent_counter_reviewer')

        # 4. Build routing_reasons & explicit unselected_experts (ALL non-selected experts marked not_executed!)
        routing_reasons: dict[str, str] = {}
        for eid in selected_primary:
            routing_reasons[eid] = '；'.join(primary_reasons.get(eid, ['按任务相关性入选']))
        if counter_triggered:
            routing_reasons['independent_counter_reviewer'] = '；'.join(counter_reasons)

        unselected_experts: list[dict[str, Any]] = []
        for eid in EXPERT_IDS_V2:
            if eid in selected_experts:
                continue
            if eid in trimmed_by_budget:
                reason = f'受 budget.max_experts={max_experts} 预算上限约束未入选（优先保留更高相关性专家）'
            elif eid == 'independent_counter_reviewer' and counter_wanted and max_experts < 2:
                reason = f'受 budget.max_experts={max_experts} 预算上限约束未能安排独立反方审查，已标注需人工复核'
            elif eid == 'independent_counter_reviewer':
                reason = '当前为低/中风险常规局部核查且未检出高风险冲突或同源争议信号，初始阶段暂不启用（支持运行中条件升级）'
            else:
                reason = f'当前研究问题与材料未命中 {self.contracts[eid].role_name_zh} 的触发条件，按需跳过'
            unselected_experts.append({
                'expert_id': eid,
                'role_name_zh': self.contracts[eid].role_name_zh,
                'status': 'not_executed',
                'reason': reason,
            })

        # 5. Construct DAG steps with explicit depends_on & execution_mode, validated via Kahn's algorithm!
        steps: list[dict[str, Any]] = []
        stage1_ids: list[str] = []
        stage2_serial_ids: list[str] = []

        # Partition primary experts: core evidence analysts run in parallel wave 1;
        # domain_specialist_expert runs serially after core analysts on high/critical risk or counter-review synthesis.
        defer_domain_serial = bool(
            'domain_specialist_expert' in selected_primary
            and len(selected_primary) >= 2
            and (risk in ('high', 'critical') or counter_triggered)
        )
        core_primary = [
            e for e in selected_primary
            if not (e == 'domain_specialist_expert' and defer_domain_serial)
        ]
        deferred_domain = [e for e in selected_primary if e not in core_primary]

        for idx, eid in enumerate(core_primary, start=1):
            step_id = f'step_{idx:02d}_{eid}'
            stage1_ids.append(step_id)
            steps.append({
                'step_id': step_id,
                'expert_id': eid,
                'role_name_zh': self.contracts[eid].role_name_zh,
                'stage_role': 'primary_analysis',
                'depends_on': [],
                'parallel_safe': self.contracts[eid].parallel_safe,
            })

        for eid in deferred_domain:
            step_id = f'step_{len(steps) + 1:02d}_{eid}'
            stage2_serial_ids.append(step_id)
            steps.append({
                'step_id': step_id,
                'expert_id': eid,
                'role_name_zh': self.contracts[eid].role_name_zh,
                'stage_role': 'domain_synthesis',
                'depends_on': list(stage1_ids),
                'parallel_safe': False,
            })

        if counter_triggered:
            upstream_for_counter = stage2_serial_ids if stage2_serial_ids else stage1_ids
            step_id = f'step_{len(steps) + 1:02d}_independent_counter_reviewer'
            steps.append({
                'step_id': step_id,
                'expert_id': 'independent_counter_reviewer',
                'role_name_zh': self.contracts['independent_counter_reviewer'].role_name_zh,
                'stage_role': 'independent_counter_review',
                'depends_on': list(upstream_for_counter),
                'parallel_safe': False,
                'blind_to_proponent_verdict': True,
            })

        dag_validation = _validate_dag_via_registry(steps)
        if not dag_validation.get('valid'):
            raise RuntimeError(f"动态专家路由生成的 DAG 校验失败：{dag_validation.get('errors')}")

        layers = dag_validation['parallel_layers']
        if len(steps) == 1:
            execution_mode = 'single'
        elif len(layers) == 1 and len(layers[0]) > 1:
            execution_mode = 'parallel'
        elif any(len(layer) > 1 for layer in layers) and len(layers) > 1:
            execution_mode = 'serial_dependent'
        else:
            execution_mode = 'serial_dependent'

        stages: list[dict[str, Any]] = []
        step_by_id = {s['step_id']: s for s in steps}
        for wave_idx, layer_step_ids in enumerate(layers, start=1):
            wave_mode = 'parallel' if len(layer_step_ids) > 1 else ('single' if len(steps) == 1 else 'serial_dependent')
            stages.append({
                'stage_index': wave_idx,
                'execution_mode': wave_mode,
                'step_ids': list(layer_step_ids),
                'experts': [step_by_id[sid]['expert_id'] for sid in layer_step_ids],
                'depends_on_stages': [wave_idx - 1] if wave_idx > 1 else [],
            })

        est_tools = max(1, sum(min(3, len(self.contracts[e].allowed_tools)) for e in selected_experts))
        est_model_calls = budget_norm['max_model_calls'] if budget_norm['max_model_calls'] > 0 else 0
        estimated_resources = {
            'is_estimate': True,
            'estimate_label': '运行前预估值（非实测消耗）',
            'estimated_experts_count': len(selected_experts),
            'estimated_tool_calls': min(est_tools, budget_norm['max_tool_calls']),
            'estimated_model_calls': est_model_calls,
            'estimated_wall_s_range': [0.05, round(max(0.5, len(selected_experts) * 0.4), 2)],
            'estimated_tokens': None,
            'estimated_cost_usd': None,
            'note': '离线确定性模式下预估模型调用为 0，Token 与费用均标为 null（绝不预估或伪造账单数字）。',
        }

        requires_human_review = bool(
            risk in ('high', 'critical')
            or counter_triggered
            or (counter_wanted and not counter_triggered)
            or bool(trimmed_by_budget)
            or not paragraphs
        )

        return {
            'schema': 'lunheng.expert-router.v8',
            'selected_experts': selected_experts,
            'unselected_experts': unselected_experts,
            'routing_reasons': routing_reasons,
            'execution_plan': {
                'execution_mode': execution_mode,
                'stages': stages,
                'steps': steps,
                'parallel_layers': layers,
                'topological_order': dag_validation['topological_order'],
                'dag_validation': dag_validation,
            },
            'estimated_resources': estimated_resources,
            'requires_human_review': requires_human_review,
            'counter_review_triggered': counter_triggered,
            'counter_review_trigger_reasons': counter_reasons,
            'risk_level': risk,
            'discipline': disc,
            'study_type': stype,
            'budget_applied': budget_norm,
        }


def route_experts_v2(
    *,
    research_question: str = '',
    issue: str = '',
    document: dict[str, Any] | None = None,
    discipline: str = 'general',
    study_type: str = 'unspecified',
    existing_evidence: Any = None,
    risk_level: str = 'medium',
    budget: dict[str, Any] | None = None,
    prior_expert_results: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Public entry point for dynamic scientific expert routing."""
    return DynamicExpertRouter().route(
        research_question=research_question,
        issue=issue,
        document=document,
        discipline=discipline,
        study_type=study_type,
        existing_evidence=existing_evidence,
        risk_level=risk_level,
        budget=budget,
        prior_expert_results=prior_expert_results,
    )


# ---------------------------------------------------------------------------
# Anti-Pseudo-Independence Audit (Critical Invariant)
# ---------------------------------------------------------------------------

def audit_expert_independence_v2(
    expert_outputs: list[dict[str, Any]],
    *,
    papers: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Audit true evidence & model independence across participating experts / opinions.

    CRITICAL ANTI-PSEUDO-INDEPENDENCE INVARIANT:
    If participating opinions rely on:
      - the SAME source evidence (same document hash, dataset, cohort, or paper ID), OR
      - the SAME model backend (e.g. different prompts of one LLM), OR
      - the SAME deterministic rule family on the same material, OR
      - undisclosed / missing source provenance,
    this function MUST emit:
      - `independence_verified = False`
      - `independence_status = 'independence_insufficiently_confirmed'`
      - `independence_label_zh = '独立性未充分确认'`
    and NEVER count N shared-source / same-model agents as N independent sources!
    """
    valid_ops = [o for o in (expert_outputs or []) if isinstance(o, dict)]
    raw_opinion_count = len(valid_ops)

    source_sets: list[set[str]] = []
    evidence_hash_sets: list[set[str]] = []
    paragraph_sets: list[set[str]] = []
    model_backends: list[str] = []
    rule_families: list[str] = []
    undisclosed_opinions: list[str] = []

    for idx, op in enumerate(valid_ops):
        label = str(op.get('expert_id') or op.get('agent_id') or f'opinion_{idx + 1}')
        prov = _as_dict(op.get('provenance'))
        raw_sources: set[str] = set()
        raw_hashes: set[str] = set()
        raw_paras: set[str] = set()

        for src in _as_list(op.get('source_evidence')):
            if isinstance(src, dict):
                sid = str(
                    src.get('source_id')
                    or src.get('dataset_id')
                    or src.get('paper_id')
                    or src.get('document_hash')
                    or src.get('id')
                    or src.get('source')
                    or ''
                ).strip()
                if sid:
                    raw_sources.add(sid)
                sh = str(src.get('evidence_hash') or src.get('content_sha256') or src.get('sha256') or '').strip()
                if sh:
                    raw_hashes.add(sh)
            elif isinstance(src, str) and src.strip():
                raw_sources.add(src.strip())

        for sid in _as_list(prov.get('evidence_sources')):
            if str(sid).strip():
                raw_sources.add(str(sid).strip())
        for sh in _as_list(prov.get('evidence_hashes')):
            if str(sh).strip():
                raw_hashes.add(str(sh).strip())

        # Track verbatim manuscript paragraph anchors (without external paper_id) so multiple opinions
        # analyzing the exact same manuscript paragraph are never miscounted as independent empirical sources.
        has_distinct_external_paper = any(
            isinstance(src, dict) and str(src.get('paper_id') or '').strip()
            for src in _as_list(op.get('source_evidence'))
        )
        if not has_distinct_external_paper:
            for q in _as_list(op.get('direct_quotes')):
                if isinstance(q, dict):
                    loc = _as_dict(q.get('locator'))
                    pid = str(q.get('paragraph_id') or loc.get('paragraph_id') or '').strip()
                    if pid:
                        raw_paras.add(pid)
            for loc in _as_list(op.get('evidence_locations')):
                if isinstance(loc, dict) and str(loc.get('paragraph_id') or '').strip() and not str(loc.get('paper_id') or '').strip():
                    raw_paras.add(str(loc['paragraph_id']).strip())

        if not raw_sources and not raw_hashes:
            undisclosed_opinions.append(label)

        backend = str(
            prov.get('model_backend')
            or op.get('model_backend')
            or ('offline_deterministic' if prov.get('execution_mode') == 'offline_deterministic' else '')
        ).strip()
        if not backend:
            backend = 'undisclosed_backend'
            undisclosed_opinions.append(label)
        model_backends.append(backend)

        rfamily = str(prov.get('rule_family') or op.get('rule_family') or '').strip()
        if rfamily:
            rule_families.append(rfamily)

        source_sets.append(raw_sources)
        evidence_hash_sets.append(raw_hashes)
        paragraph_sets.append(raw_paras)

    pseudo_reasons: list[str] = []
    shared_evidence_sources: list[str] = []
    shared_evidence_hashes: list[str] = []
    shared_model_backends: list[str] = []
    shared_rule_families: list[str] = []

    if raw_opinion_count >= 2:
        src_counter: Counter[str] = Counter()
        for sset in source_sets:
            for s in sset:
                src_counter[s] += 1
        shared_evidence_sources = sorted(k for k, v in src_counter.items() if v >= 2)
        if shared_evidence_sources:
            pseudo_reasons.append(
                f"多方意见共享同一原始证据来源（{', '.join(shared_evidence_sources[:5])}），不得计为多份独立证据"
            )

        hash_counter: Counter[str] = Counter()
        for hset in evidence_hash_sets:
            for h in hset:
                hash_counter[h] += 1
        shared_evidence_hashes = sorted(k for k, v in hash_counter.items() if v >= 2)
        if shared_evidence_hashes:
            pseudo_reasons.append('多方意见引用了相同哈希指纹的底层证据片段（shared_evidence_hash）')

        mb_counter = Counter(model_backends)
        shared_model_backends = sorted(k for k, v in mb_counter.items() if v >= 2 and k != 'undisclosed_backend')
        if shared_model_backends:
            pseudo_reasons.append(
                f"多个角色共享同一模型/执行后端（{', '.join(shared_model_backends)}），同源提示词一致不构成独立专家共识"
            )

        rf_counter = Counter(rule_families)
        shared_rule_families = sorted(k for k, v in rf_counter.items() if v >= 2)
        if shared_rule_families:
            pseudo_reasons.append(
                f"多个专家基于同一确定性规则族（{', '.join(shared_rule_families)}）运行，需防规则同源共振"
            )

    if undisclosed_opinions:
        pseudo_reasons.append(
            f"部分意见未完整披露证据来源或执行后端（{', '.join(sorted(set(undisclosed_opinions))[:5])}），无法确认独立性"
        )

    # Also consult cross_paper_network_v2.analyze_evidence_independence when 2+ empirical papers exist!
    cross_paper_indep: dict[str, Any] | None = None
    paper_list = [p for p in (papers or []) if isinstance(p, dict)]
    if len(paper_list) >= 2:
        from prototype.cross_paper_network_v2 import analyze_evidence_independence

        cross_paper_indep = analyze_evidence_independence(paper_list)
        summary = _as_dict(cross_paper_indep.get('summary'))
        non_indep_pairs = int(summary.get('non_independent_pairs') or 0)
        part_dep_pairs = int(summary.get('partially_dependent_pairs') or 0)
        unconf_pairs = int(summary.get('independence_unconfirmed_pairs') or 0)
        if non_indep_pairs > 0:
            pseudo_reasons.append(f'跨论文证据独立性核查发现 {non_indep_pairs} 对非独立/共享数据源研究')
        if part_dep_pairs > 0:
            pseudo_reasons.append(f'跨论文证据独立性核查发现 {part_dep_pairs} 对部分依赖研究')
        if unconf_pairs > 0:
            pseudo_reasons.append(f'跨论文证据独立性核查发现 {unconf_pairs} 对来源信息未披露（独立性未确认）')

    # Compute honest effective_independent_sources without ever inflating shared-source N -> N.
    if raw_opinion_count == 0:
        effective_min, effective_max = 0, 0
    elif raw_opinion_count == 1:
        effective_min, effective_max = (1, 1) if not undisclosed_opinions else (0, 1)
    else:
        # Cluster opinions by union-find over shared sources / hashes / backends / rule_families.
        parent = list(range(raw_opinion_count))

        def _find(x: int) -> int:
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        def _union(a: int, b: int) -> None:
            ra, rb = _find(a), _find(b)
            if ra != rb:
                parent[rb] = ra

        for i in range(raw_opinion_count):
            for j in range(i + 1, raw_opinion_count):
                same_src = bool(source_sets[i] & source_sets[j])
                same_hash = bool(evidence_hash_sets[i] & evidence_hash_sets[j])
                same_para = bool(paragraph_sets[i] & paragraph_sets[j])
                same_backend = (
                    model_backends[i] == model_backends[j]
                    and model_backends[i] != 'undisclosed_backend'
                )
                same_rule = (
                    i < len(rule_families) and j < len(rule_families)
                    and bool(rule_families[i]) and rule_families[i] == rule_families[j]
                )
                if same_src or same_hash or same_para or same_backend or same_rule:
                    _union(i, j)

        clusters = len({_find(i) for i in range(raw_opinion_count)})
        if undisclosed_opinions:
            effective_min = 1
            effective_max = max(1, clusters)
        else:
            effective_min = clusters
            effective_max = clusters

    # Incorporate cross-paper effective independent count if papers were the primary evidence base
    if cross_paper_indep is not None:
        cp_sum = _as_dict(cross_paper_indep.get('summary'))
        cp_min = cp_sum.get('effective_independent_sources_min')
        cp_max = cp_sum.get('effective_independent_sources_max')
        if isinstance(cp_min, int) and isinstance(cp_max, int):
            if pseudo_reasons:
                effective_min = min(effective_min, cp_min) if effective_min > 0 else cp_min
                effective_max = min(effective_max, cp_max) if effective_max > 0 else cp_max

    # Determine final independence verdict strictly obeying anti-pseudo-independence invariant
    if raw_opinion_count <= 1 and not (cross_paper_indep and not pseudo_reasons):
        independence_verified = False
        independence_status = INDEPENDENCE_INSUFFICIENT_STATUS
        independence_label_zh = INDEPENDENCE_INSUFFICIENT_LABEL
        if raw_opinion_count == 1 and not pseudo_reasons:
            pseudo_reasons.append('仅单一专家/单一来源意见，尚未获得独立交叉印证')
    elif pseudo_reasons:
        independence_verified = False
        independence_status = INDEPENDENCE_INSUFFICIENT_STATUS
        independence_label_zh = INDEPENDENCE_INSUFFICIENT_LABEL
    else:
        independence_verified = True
        independence_status = INDEPENDENCE_VERIFIED_STATUS
        independence_label_zh = '多源独立性已核验'

    return {
        'independence_verified': independence_verified,
        'independence_status': independence_status,
        'independence_label_zh': independence_label_zh,
        'independent_consensus_allowed': independence_verified,
        'raw_opinion_count': raw_opinion_count,
        'effective_independent_sources': effective_min if effective_min == effective_max else [effective_min, effective_max],
        'effective_independent_sources_min': effective_min,
        'effective_independent_sources_max': effective_max,
        'shared_evidence_sources': shared_evidence_sources,
        'shared_evidence_hashes': shared_evidence_hashes,
        'shared_model_backends': shared_model_backends,
        'shared_rule_families': shared_rule_families,
        'undisclosed_provenance_opinions': sorted(set(undisclosed_opinions)),
        'pseudo_independence_reasons': pseudo_reasons,
        'cross_paper_independence': cross_paper_indep,
        'notice': (
            f'独立性审计结论：{independence_label_zh}。'
            + (' 同源证据/同模型后端/同规则族或来源未披露时，严禁将多代理一致计为多份独立证据。' if not independence_verified else ' 参与意见具备互不重叠的已披露证据来源与独立验证路径。')
        ),
    }


# ---------------------------------------------------------------------------
# Non-Majority-Vote Conflict Adjudicator (adjudicate_expert_conflicts_v2)
# ---------------------------------------------------------------------------

def _classify_opinion_stance(op: dict[str, Any]) -> str:
    explicit = str(op.get('stance') or op.get('position') or '').strip().lower()
    if explicit in ('support', 'proponent', 'pro', 'affirmative', 'consistent'):
        return 'proponent'
    if explicit in ('oppose', 'counter', 'con', 'refute', 'conflict', 'caution'):
        return 'counter'
    if explicit in ('insufficient', 'abstain', 'uncertain', 'indeterminate'):
        return 'insufficient'

    if op.get('expert_id') == 'independent_counter_reviewer':
        return 'counter'
    counter_args = _as_list(op.get('counterarguments'))
    support_args = _as_list(op.get('supporting_arguments'))
    if op.get('verbatim_verification_failed'):
        return 'insufficient'
    if not support_args and not counter_args:
        return 'insufficient'
    if len(counter_args) > len(support_args):
        return 'counter'
    return 'proponent'


def _evidence_quality_score(op: dict[str, Any]) -> tuple[float, str]:
    """Compute evidence-grounded weight (0..1) from verifiable evidence tiers — NOT raw agent vote count."""
    if op.get('verbatim_verification_failed'):
        return 0.1, 'unverified_quotes_penalized'
    vquotes = [q for q in _as_list(op.get('direct_quotes')) if isinstance(q, dict) and q.get('verified', True)]
    sources = _as_list(op.get('source_evidence'))
    if not sources and not vquotes:
        return 0.15, 'no_grounded_evidence'

    tier_scores: list[float] = []
    for src in sources:
        if not isinstance(src, dict):
            tier_scores.append(0.35)
            continue
        tier = str(src.get('quality_tier') or src.get('access_level') or src.get('provenance_tier') or '').lower()
        if tier in ('computed_facts', 'raw_experiment_rows', 'open_fulltext', 'structured_extractable', 'deterministic_audit'):
            tier_scores.append(0.9)
        elif tier in ('pdf_embedded_vector', 'manuscript_verbatim', 'user_authorized_fulltext'):
            tier_scores.append(0.75)
        elif tier in ('abstract_only', 'ocr_extracted', 'pixel_estimated'):
            tier_scores.append(0.4)
        elif tier in ('metadata_only', 'model_inferred', 'unavailable_restricted', 'undisclosed'):
            tier_scores.append(0.2)
        else:
            tier_scores.append(0.55)

    base = max(tier_scores) if tier_scores else 0.35
    if vquotes:
        base = min(1.0, base + 0.1)
    else:
        base = min(base, 0.45)
    label = 'high_verifiable_evidence' if base >= 0.75 else ('moderate_evidence' if base >= 0.45 else 'weak_or_limited_evidence')
    return round(base, 3), label


def adjudicate_expert_conflicts_v2(
    expert_outputs: list[dict[str, Any]],
    *,
    counter_review: dict[str, Any] | None = None,
    independence_audit: dict[str, Any] | None = None,
    conflict_explanations: list[dict[str, Any]] | None = None,
    document: dict[str, Any] | None = None,
    papers: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Evidence-weighted, non-majority-vote scientific conflict adjudicator.

    HARD INVARIANTS:
    - NEVER uses simple majority vote (`majority_vote_used = False`,
      `adjudication_method = 'evidence_weighted_non_majority'`).
    - Evaluates all 7 scientific factors.
    - Outputs all 6 required sections:
      `consensus_points`, `disagreement_points`, `supporting_evidence_by_position`,
      `unresolved_key_questions`, `author_confirmation_required`,
      `external_specialist_required`.
    - Preserves unresolvable disputes as `status = 'disputed_preserved'` rather than
      forcing a single fake verdict!
    """
    ops = [o for o in (expert_outputs or []) if isinstance(o, dict)]
    indep = independence_audit or audit_expert_independence_v2(ops, papers=papers)
    expls = list(conflict_explanations or [])
    if not expls and isinstance(counter_review, dict):
        expls = list(_as_list(_as_dict(counter_review.get('stage_4_conflict_explanation')).get('conflicts')))

    # Group opinions by stance and collapse shared-source duplicates so N agents on 1 source never outvote 1 independent evidence item!
    by_position: dict[str, list[dict[str, Any]]] = {'proponent': [], 'counter': [], 'insufficient': []}
    for op in ops:
        by_position[_classify_opinion_stance(op)].append(op)

    def _effective_position_strength(items: list[dict[str, Any]]) -> dict[str, Any]:
        if not items:
            return {'raw_agent_count': 0, 'effective_evidence_clusters': 0, 'max_quality': 0.0, 'weighted_strength': 0.0}
        # Deduplicate by primary source key / model_backend so multiple agents sharing one source count once.
        cluster_best: dict[str, float] = {}
        for idx, it in enumerate(items):
            qscore, _ = _evidence_quality_score(it)
            prov = _as_dict(it.get('provenance'))
            srcs = sorted(
                str(s.get('source_id') or s.get('dataset_id') or s.get('paper_id') or s.get('document_hash') or s.get('id') or '')
                for s in _as_list(it.get('source_evidence'))
                if isinstance(s, dict)
            )
            srcs = [s for s in srcs if s]
            cluster_key = '|'.join(srcs[:3]) if srcs else str(prov.get('model_backend') or f'undisclosed_{idx}')
            cluster_best[cluster_key] = max(cluster_best.get(cluster_key, 0.0), qscore)
        max_q = max(cluster_best.values()) if cluster_best else 0.0
        # Sub-linear sum across truly distinct clusters only
        total_w = round(sum(cluster_best.values()), 3)
        return {
            'raw_agent_count': len(items),
            'effective_evidence_clusters': len(cluster_best),
            'max_quality': round(max_q, 3),
            'weighted_strength': total_w,
        }

    pro_strength = _effective_position_strength(by_position['proponent'])
    con_strength = _effective_position_strength(by_position['counter'])

    # Build supporting_evidence_by_position
    supporting_evidence_by_position: dict[str, list[dict[str, Any]]] = {}
    for pos_name, items in by_position.items():
        if not items:
            continue
        entries: list[dict[str, Any]] = []
        for it in items:
            qscore, qlabel = _evidence_quality_score(it)
            entries.append({
                'expert_id': it.get('expert_id'),
                'expert_role': it.get('expert_role'),
                'evidence_quality_score': qscore,
                'evidence_quality_label': qlabel,
                'verified_quotes': [
                    q.get('quote') if isinstance(q, dict) else str(q)
                    for q in _as_list(it.get('direct_quotes'))[:4]
                ],
                'evidence_locations': _as_list(it.get('evidence_locations'))[:5],
                'source_evidence': _as_list(it.get('source_evidence'))[:5],
                'key_arguments': (_as_list(it.get('supporting_arguments')) if pos_name == 'proponent' else _as_list(it.get('counterarguments')) or _as_list(it.get('supporting_arguments')))[:4],
            })
        supporting_evidence_by_position[pos_name] = entries

    # Build all 7 explicit factor analyses
    quality_scores = [_evidence_quality_score(o)[0] for o in ops]
    has_authority_violation = any('authority_boundary_violation' in _as_list(o.get('validation_flags')) for o in ops)
    has_verbatim_failure = any(bool(o.get('verbatim_verification_failed')) for o in ops)
    complete_chains = sum(
        1 for o in ops
        if _as_list(o.get('direct_quotes')) and _as_list(o.get('evidence_locations')) and (
            _as_list(o.get('supporting_arguments')) or _as_list(o.get('counterarguments'))
        )
    )
    unknowns: list[str] = []
    for o in ops:
        unc = str(o.get('uncertainty') or '').strip()
        if unc and unc not in unknowns:
            unknowns.append(unc)
        for lim in _as_list(o.get('limitations')):
            l_str = str(lim).strip()
            if l_str and any(k in l_str for k in ('缺失', '原始数据', '未核验', '未披露', '不足', 'missing', 'raw data', 'metadata_only', 'abstract_only')):
                if l_str not in unknowns:
                    unknowns.append(l_str)

    contextual_diffs = [e for e in expls if e.get('conflict_category') == 'contextual_difference']
    real_contradictions = [e for e in expls if e.get('conflict_category') == 'real_contradiction']
    insufficient_expls = [e for e in expls if e.get('conflict_category') == 'insufficient_evidence']

    factor_analysis: dict[str, dict[str, Any]] = {
        'evidence_source_quality': {
            'avg_quality_score': round(sum(quality_scores) / len(quality_scores), 3) if quality_scores else 0.0,
            'max_quality_score': round(max(quality_scores), 3) if quality_scores else 0.0,
            'verbatim_failures_detected': has_verbatim_failure,
            'summary': (
                f'共评估 {len(ops)} 份专家意见，最高证据质量分 {round(max(quality_scores), 3) if quality_scores else 0.0}；'
                + ('存在未通过逐字核验的引文，已自动降权并隔离。' if has_verbatim_failure else '全部已采纳引文均通过逐字定位核验。')
            ),
        },
        'evidence_independence': {
            'independence_verified': bool(indep.get('independence_verified', False)),
            'independence_status': indep.get('independence_status', INDEPENDENCE_INSUFFICIENT_STATUS),
            'independence_label_zh': indep.get('independence_label_zh', INDEPENDENCE_INSUFFICIENT_LABEL),
            'raw_opinion_count': indep.get('raw_opinion_count', len(ops)),
            'effective_independent_sources': indep.get('effective_independent_sources', 0),
            'summary': indep.get('notice', ''),
        },
        'applicable_research_conditions': {
            'contextual_differences_count': len(contextual_diffs),
            'contextual_details': [e.get('explanation', '') for e in contextual_diffs[:4]],
            'summary': (
                f'识别到 {len(contextual_diffs)} 项实验条件/样本人群/研究方法/口径差异，须区分语境差异与真实矛盾。'
                if contextual_diffs else '未检出跨研究语境差异，但仍须遵守原稿声明的样本与站点适用边界。'
            ),
        },
        'expert_authority_scope': {
            'all_within_contract_boundaries': not has_authority_violation,
            'participating_experts': [str(o.get('expert_id') or '') for o in ops],
            'summary': (
                '存在越权表述（已拦截并强制人工复核）。'
                if has_authority_violation else '所有专家输出均限定在各自合同授权边界内，未作录用/拒稿或自动关单操作。'
            ),
        },
        'reasoning_chain_completeness': {
            'complete_chains_count': complete_chains,
            'total_opinions': len(ops),
            'completeness_ratio': round(complete_chains / len(ops), 3) if ops else 0.0,
            'summary': f'{complete_chains}/{len(ops)} 份专家意见具备完整的「逐字引文 -> 定位坐标 -> 论证链条」。',
        },
        'counter_evidence_strength': {
            'proponent_strength': pro_strength,
            'counter_strength': con_strength,
            'real_contradictions_count': len(real_contradictions),
            'summary': (
                f'正方有效证据簇 {pro_strength["effective_evidence_clusters"]}（最高质量 {pro_strength["max_quality"]}），'
                f'反方有效证据簇 {con_strength["effective_evidence_clusters"]}（最高质量 {con_strength["max_quality"]}）；'
                '按证据质量与独立性而非人数多数进行加权比较。'
            ),
        },
        'current_unknowns': {
            'unknowns_count': len(unknowns),
            'items': unknowns[:8],
            'summary': f'当前仍存在 {len(unknowns)} 项待查明未知因素或材料边界限制。',
        },
    }

    # Build the 6 required adjudication sections
    consensus_points: list[dict[str, Any]] = []
    disagreement_points: list[dict[str, Any]] = []
    unresolved_key_questions: list[str] = []
    author_confirmation_required: list[str] = []
    external_specialist_required: list[str] = []

    has_pro_vs_con = bool(by_position['proponent']) and bool(by_position['counter'])
    # Also check explicit counterarguments inside outputs or conflict explanations
    explicit_conflict_present = bool(real_contradictions or contextual_diffs or has_pro_vs_con)

    # Disagreement points from conflict explanations + pro-vs-con positions
    for ex in expls:
        if ex.get('conflict_category') in ('real_contradiction', 'contextual_difference', 'insufficient_evidence'):
            disagreement_points.append({
                'conflict_id': ex.get('conflict_id') or f'conflict_{len(disagreement_points) + 1}',
                'conflict_category': ex.get('conflict_category'),
                'sub_type': ex.get('sub_type'),
                'topic': ex.get('topic') or '观点或证据张力',
                'explanation': ex.get('explanation') or '',
                'preserved': True,
            })

    if has_pro_vs_con and not any(d.get('topic') == '正方与反方观点分歧' for d in disagreement_points):
        pro_summary = '; '.join(
            str(a) for o in by_position['proponent'] for a in _as_list(o.get('supporting_arguments'))[:2]
        )[:260]
        con_summary = '; '.join(
            str(a) for o in by_position['counter'] for a in (_as_list(o.get('counterarguments')) or _as_list(o.get('supporting_arguments')))[:2]
        )[:260]
        disagreement_points.append({
            'conflict_id': f'conflict_{len(disagreement_points) + 1}',
            'conflict_category': 'real_contradiction' if not contextual_diffs else 'contextual_difference',
            'sub_type': 'proponent_vs_counter_review',
            'topic': '正方与反方观点分歧',
            'proponent_position': pro_summary or '支持原主张或正方解释',
            'counter_position': con_summary or '提出反方证据、替代解释或边界限制',
            'explanation': (
                f'正方（{pro_strength["raw_agent_count"]} 位代理 / {pro_strength["effective_evidence_clusters"]} 个有效证据簇）与'
                f'反方（{con_strength["raw_agent_count"]} 位代理 / {con_strength["effective_evidence_clusters"]} 个有效证据簇）存在实质分歧；'
                '禁止通过简单多数决强行消解，双方论据已完整保留。'
            ),
            'preserved': True,
        })

    # Consensus points (strictly annotated with independence status!)
    if not has_pro_vs_con and ops and not all(_classify_opinion_stance(o) == 'insufficient' for o in ops):
        consensus_type = (
            'independent_corroborated'
            if indep.get('independence_verified')
            else f'non_independent_alignment ({INDEPENDENCE_INSUFFICIENT_LABEL})'
        )
        seen_args: set[str] = set()
        for o in ops:
            for arg in _as_list(o.get('supporting_arguments'))[:2]:
                s = str(arg).strip()
                if s and s not in seen_args:
                    seen_args.add(s)
                    consensus_points.append({
                        'point': s,
                        'supporting_experts': [o.get('expert_id')],
                        'consensus_basis': consensus_type,
                        'independence_verified': bool(indep.get('independence_verified', False)),
                        'independence_label_zh': indep.get('independence_label_zh', INDEPENDENCE_INSUFFICIENT_LABEL),
                    })
    elif ops:
        # Even in a dispute, note shared procedural/factual baselines (e.g., both agree on observed sample size or missing data)
        if unknowns:
            consensus_points.append({
                'point': f'各方均确认存在需补充查明的证据边界或未知因素（共 {len(unknowns)} 项）',
                'supporting_experts': [str(o.get('expert_id') or '') for o in ops],
                'consensus_basis': 'procedural_uncertainty_acknowledgment',
                'independence_verified': bool(indep.get('independence_verified', False)),
                'independence_label_zh': indep.get('independence_label_zh', INDEPENDENCE_INSUFFICIENT_LABEL),
            })

    # Unresolved key questions, author confirmation & external specialist lists
    for d in disagreement_points:
        q = f"如何基于原始数据或补充实验消解「{d.get('topic')}」？（分类：{d.get('conflict_category')}）"
        if q not in unresolved_key_questions:
            unresolved_key_questions.append(q)
    for u in unknowns[:5]:
        if u not in unresolved_key_questions:
            unresolved_key_questions.append(u)

    for o in ops:
        act = str(o.get('recommended_action') or '').strip()
        if act and act not in author_confirmation_required:
            author_confirmation_required.append(act)
    if has_verbatim_failure:
        author_confirmation_required.append('核实被逐字核验护栏拦截的未落地引文或页码，提供准确原文出处。')
    if not indep.get('independence_verified') and len(ops) >= 2:
        author_confirmation_required.append(f'当前多方意见处于「{INDEPENDENCE_INSUFFICIENT_LABEL}」状态，须由作者补充独立来源证据或交由独立审稿人核查。')

    # Determine when external human specialist is required
    for o in ops:
        eid = str(o.get('expert_id') or '')
        if eid in ('domain_specialist_expert', 'statistical_methodology_expert', 'independent_counter_reviewer'):
            for lim in _as_list(o.get('limitations')):
                lstr = str(lim)
                if any(k in lstr for k in ('生物统计', '领域', '临床', '外部专家', 'biostatistician', 'specialist', 'raw data', '原始数据')):
                    msg = f'{o.get("expert_role") or eid}：{lstr}'
                    if msg not in external_specialist_required:
                        external_specialist_required.append(msg)
    if real_contradictions or has_pro_vs_con:
        spec_msg = '存在实质性正反分歧或真实证据冲突，建议由独立学科领域专家与统计方法学家进行同行复核。'
        if spec_msg not in external_specialist_required:
            external_specialist_required.append(spec_msg)

    # Final adjudication status (strictly honest, NEVER forced consensus!)
    all_insufficient = (not ops) or all(_classify_opinion_stance(o) == 'insufficient' for o in ops)
    doc_empty = not _extract_paragraphs(document) and not (papers or []) and not any(_as_list(o.get('direct_quotes')) for o in ops)
    only_insufficient_expls = bool(insufficient_expls) and not real_contradictions and not contextual_diffs and not has_pro_vs_con

    # Check if there is an unambiguous deterministic contradiction resolved by raw computed facts / exact math
    has_deterministic_raw_proof = any(
        isinstance(s, dict) and s.get('quality_tier') in ('computed_facts', 'raw_experiment_rows')
        for o in ops for s in _as_list(o.get('source_evidence'))
    )

    if all_insufficient or doc_empty or only_insufficient_expls or (has_verbatim_failure and not any(_as_list(o.get('direct_quotes')) for o in ops)):
        status = 'insufficient_evidence'
    elif has_pro_vs_con or real_contradictions or (contextual_diffs and con_strength['max_quality'] >= 0.35):
        # Preserve dispute! Even if 4 proponents outnumber 1 counter-reviewer, NEVER majority-vote it away!
        status = 'disputed_preserved'
    elif explicit_conflict_present:
        status = 'disputed_preserved'
    elif not indep.get('independence_verified') and len(ops) >= 2 and not has_deterministic_raw_proof:
        # Opinions align only on shared source / same model without independent corroboration -> preserve honest caution
        status = 'resolved_with_evidence' if (max(quality_scores or [0.0]) >= 0.7 and not unknowns) else 'disputed_preserved'
    else:
        status = 'resolved_with_evidence'

    # If multiple non-independent opinions all agreed ONLY because they shared the same source/model AND there's uncertainty or no raw deterministic proof, do not claim resolved consensus
    if status == 'resolved_with_evidence' and (not quality_scores or max(quality_scores) < 0.45):
        status = 'insufficient_evidence'

    return {
        'schema': SCHEMA_ADJUDICATION_V2,
        'adjudication_method': 'evidence_weighted_non_majority',
        'majority_vote_used': False,
        'auto_ticket_closure': False,
        'status': status,
        'independence_verified': bool(indep.get('independence_verified', False)),
        'independence_status': indep.get('independence_status', INDEPENDENCE_INSUFFICIENT_STATUS),
        'independence_label_zh': indep.get('independence_label_zh', INDEPENDENCE_INSUFFICIENT_LABEL),
        'factor_analysis': factor_analysis,
        'consensus_points': consensus_points,
        'disagreement_points': disagreement_points,
        'supporting_evidence_by_position': supporting_evidence_by_position,
        'unresolved_key_questions': unresolved_key_questions,
        'author_confirmation_required': author_confirmation_required,
        'external_specialist_required': external_specialist_required,
        'requires_human_review': bool(
            status != 'resolved_with_evidence'
            or not indep.get('independence_verified')
            or bool(author_confirmation_required)
            or bool(external_specialist_required)
        ),
        'epistemic_notice': (
            f'本裁决采用证据质量与独立性加权机制（majority_vote_used=False），当前独立性结论为「{indep.get("independence_label_zh", INDEPENDENCE_INSUFFICIENT_LABEL)}」；'
            '无法以确凿证据消解的分歧原样保留为 disputed_preserved，绝不强行折中或自动关闭工单。'
        ),
    }


# ---------------------------------------------------------------------------
# 5-Stage Independent Counter-Review Engine
# ---------------------------------------------------------------------------

class IndependentCounterReviewEngine:
    """5-stage independent adversarial counter-review & evidence cross-verification engine."""

    def run(
        self,
        *,
        task_id: str,
        research_question: str,
        document: dict[str, Any] | None = None,
        existing_evidence: Any = None,
        initial_expert_outputs: list[dict[str, Any]] | None = None,
        discipline: str = 'general',
        study_type: str = 'unspecified',
        risk_level: str = 'high',
        tool_call_counter: list[int] | None = None,
    ) -> dict[str, Any]:
        """Execute all 5 explicit stages of independent counter-review."""
        def _count_tool(n: int = 1) -> None:
            if tool_call_counter is not None:
                tool_call_counter[0] += n

        initial_ops = [copy.deepcopy(o) for o in (initial_expert_outputs or []) if isinstance(o, dict)]
        doc = _as_dict(document)
        paragraphs = _extract_paragraphs(doc)
        papers = _extract_papers(doc, existing_evidence)

        # ------------------------------------------------------------------
        # Stage 1: Initial Analysis Snapshot (recorded separately; Stage 2 does NOT copy its verdict)
        # ------------------------------------------------------------------
        stage_1 = {
            'stage': 'stage_1_initial_analysis',
            'label_zh': '原始分析',
            'participating_experts': [str(o.get('expert_id') or '') for o in initial_ops],
            'initial_opinions_count': len(initial_ops),
            'initial_claims_summary': [
                {
                    'expert_id': o.get('expert_id'),
                    'expert_role': o.get('expert_role'),
                    'stance': _classify_opinion_stance(o),
                    'confidence': o.get('confidence'),
                    'supporting_arguments_count': len(_as_list(o.get('supporting_arguments'))),
                    'counterarguments_count': len(_as_list(o.get('counterarguments'))),
                    'source_ids': [
                        str(s.get('source_id') or s.get('paper_id') or s.get('dataset_id') or s.get('id') or '')
                        for s in _as_list(o.get('source_evidence'))
                        if isinstance(s, dict)
                    ],
                }
                for o in initial_ops
            ],
            'stage_2_isolation_guarantee': 'Stage 2 仅接收原始稿件与原始证据，严格隔离 Stage 1 结论与推荐动作，防止锚定顺从。',
        }

        # ------------------------------------------------------------------
        # Stage 2: Independent Counter-Review on RAW manuscript + RAW evidence ONLY
        # ------------------------------------------------------------------
        alternative_explanations: list[str] = []
        condition_pop_method_diffs: list[dict[str, Any]] = []
        overlooked_boundaries: list[str] = []
        false_positive_risks: list[str] = []
        refuting_counter_evidence: list[dict[str, Any]] = []
        counter_quotes: list[dict[str, Any]] = []
        counter_locations: list[dict[str, Any]] = []
        counter_sources: list[dict[str, Any]] = []

        compat_doc, has_raw_rows = _make_engine_compatible_doc(doc)
        doc_hash = _sha256_obj(doc) if doc else 'empty_doc'

        # Independent raw-manuscript inspection via deep_quality_engine + computed_facts + engine.review
        if compat_doc is not None:
            from prototype.deep_quality_engine import analyze_claim_strength, audit_statistical_reporting
            from prototype.engine import review as run_engine_review

            raw_review = run_engine_review(compat_doc)
            _count_tool(1)
            claim_audit = analyze_claim_strength(compat_doc, review=raw_review)
            _count_tool(1)
            stat_audit = audit_statistical_reporting(compat_doc, review=raw_review)
            _count_tool(1)

            counter_sources.append({
                'source_id': f'manuscript:{doc_hash[:12]}',
                'source_type': 'raw_manuscript_independent_scan',
                'quality_tier': 'computed_facts' if has_raw_rows else 'manuscript_verbatim',
                'evidence_hash': doc_hash,
            })

            # Check confirmed deterministic contradictions directly from raw document
            for f in _as_list(raw_review.get('findings')):
                if not isinstance(f, dict):
                    continue
                if f.get('status') == 'confirmed':
                    refuting_counter_evidence.append({
                        'kind': 'deterministic_finding',
                        'code': f.get('code'),
                        'title': f.get('title'),
                        'detail': f.get('detail') or f.get('summary') or '',
                        'strength': 'strong_refuting',
                    })
                    if 'leak' in str(f.get('code') or '').lower() or 'overlap' in str(f.get('code') or '').lower():
                        alternative_explanations.append('观察到的高准确率可能受训练集与测试集样本重叠（数据泄漏）污染，而非模型真实泛化能力。')
                    if 'scope' in str(f.get('code') or '').lower():
                        overlooked_boundaries.append('稿件仅基于单站点/局部样本却外推至普遍适用范围，忽略了跨站点外部效度边界。')

            # Claim strength risks -> alternative explanations & boundary conditions
            for item in _as_list(claim_audit.get('items')):
                if not isinstance(item, dict):
                    continue
                rtype = str(item.get('risk_type') or '')
                pid = str(item.get('locator') or '')
                para_obj = next((p for p in paragraphs if p['id'] == pid), None)
                if para_obj:
                    snip = _select_verbatim_snippet(para_obj['text'])
                    if snip:
                        counter_quotes.append({'quote': snip, 'paragraph_id': pid})
                        counter_locations.append({'paragraph_id': pid, 'section': item.get('locator_detail', {}).get('section', '')})
                if rtype in ('correlation_as_causation', 'observational_causal_language'):
                    alternative_explanations.append(
                        f'段落 {pid} 从观察性/相关性证据推导出因果结论；未测量的混杂变量、选择偏倚或反向因果均可能作为替代解释。'
                    )
                    refuting_counter_evidence.append({
                        'kind': 'causal_leap_qualification',
                        'locator': pid,
                        'detail': item.get('risk_reason') or '',
                        'strength': 'qualifying_counter_evidence',
                    })
                elif rtype == 'small_sample_overgeneralization':
                    overlooked_boundaries.append(f'段落 {pid} 存在小样本或单中心外推风险：{item.get("risk_reason")}')
                    false_positive_risks.append(f'小样本估计方差较大，高点估计存在显著假阳性或偶然波动风险（{pid}）。')
                elif rtype == 'stat_vs_practical_significance':
                    false_positive_risks.append(f'段落 {pid} 可能混淆统计显著性与微小效应量的实际价值。')
                elif rtype == 'exploratory_as_confirmatory':
                    false_positive_risks.append(f'段落 {pid} 将探索性/亚组事后分析表述为确证性发现，存在多重比较假阳性风险。')
                elif rtype == 'limitation_conclusion_conflict':
                    refuting_counter_evidence.append({
                        'kind': 'internal_limitation_contradiction',
                        'locator': pid,
                        'detail': item.get('risk_reason') or '',
                        'strength': 'strong_qualifying',
                    })

            # Statistical reporting conflicts & raw-data boundaries
            for chk in _as_list(stat_audit.get('checks')):
                if not isinstance(chk, dict):
                    continue
                if chk.get('status') == 'conflict':
                    refuting_counter_evidence.append({
                        'kind': 'statistical_formula_conflict',
                        'locator': chk.get('locator'),
                        'detail': chk.get('detail'),
                        'verification_boundary': chk.get('verification_boundary'),
                        'strength': 'strong_refuting',
                    })
                elif chk.get('verification_boundary') == 'requires_raw_data':
                    overlooked_boundaries.append(f'统计核查 {chk.get("locator")} 缺少个体级原始数据（requires_raw_data），无法排除分布假设违背或异常值驱动。')

            if has_raw_rows:
                from prototype.computed_facts import compute_facts

                cf = compute_facts(compat_doc)
                _count_tool(1)
                for fact in _as_list(cf.get('facts')):
                    if isinstance(fact, dict) and fact.get('id') == 'accuracy.reported_comparison' and fact.get('compatible') is False:
                        refuting_counter_evidence.append({
                            'kind': 'computed_accuracy_mismatch',
                            'fact_id': 'accuracy.reported_comparison',
                            'detail': f"逐行复算准确率 {fact.get('actual_percent')}% 与稿件报告值 {fact.get('reported_percent')}% 不相容。",
                            'strength': 'strong_refuting',
                        })

            # Ensure at least one grounded verbatim quote from raw manuscript if paragraphs exist and none yet added
            if not counter_quotes and paragraphs:
                p0 = paragraphs[0]
                snip = _select_verbatim_snippet(p0['text'])
                if snip:
                    counter_quotes.append({'quote': snip, 'paragraph_id': p0['id']})
                    counter_locations.append({'paragraph_id': p0['id']})

        # Independent cross-paper conflict & contextual difference scan directly on raw papers
        if len(papers) >= 2:
            from prototype.cross_paper_network_v2 import classify_cross_paper_conflict

            for i in range(len(papers)):
                for j in range(i + 1, len(papers)):
                    pa, pb = papers[i], papers[j]
                    c_res = classify_cross_paper_conflict(pa, pb)
                    _count_tool(1)
                    c_class = str(c_res.get('conflict_class') or 'indeterminate')
                    pair_entry = {
                        'paper_a_id': pa.get('paper_id'),
                        'paper_b_id': pb.get('paper_id'),
                        'conflict_class': c_class,
                        'explanation': c_res.get('explanation') or '',
                        'require_human_review': bool(c_res.get('require_human_review', True)),
                    }
                    if c_class in ('condition_difference', 'population_difference', 'method_difference', 'statistical_definition_difference'):
                        condition_pop_method_diffs.append(pair_entry)
                        alternative_explanations.append(
                            f"研究 {pa.get('paper_id')} 与 {pb.get('paper_id')} 的差异归因于 {c_class}（语境/条件/人群/方法/口径差异），而非必然存在研究错误。"
                        )
                    elif c_class == 'true_evidence_conflict':
                        refuting_counter_evidence.append({
                            'kind': 'cross_paper_true_conflict',
                            'paper_a_id': pa.get('paper_id'),
                            'paper_b_id': pb.get('paper_id'),
                            'detail': c_res.get('explanation') or '同语境下两项研究方向或置信区间互斥',
                            'strength': 'strong_refuting',
                        })
                    elif c_class == 'indeterminate':
                        overlooked_boundaries.append(
                            f"研究 {pa.get('paper_id')} 与 {pb.get('paper_id')} 缺少足够实验语境，无法断定为真实冲突或条件差异。"
                        )

                    for p_obj in (pa, pb):
                        pid = str(p_obj.get('paper_id') or '')
                        if not any(s.get('source_id') == f'paper:{pid}' for s in counter_sources):
                            counter_sources.append({
                                'source_id': f'paper:{pid}',
                                'paper_id': pid,
                                'source_type': 'cross_paper_study',
                                'quality_tier': str(p_obj.get('access_level') or 'manuscript_verbatim'),
                                'evidence_hash': _sha256_obj(p_obj),
                            })
                        ctext = str(p_obj.get('claim_text') or p_obj.get('result_text') or '')
                        if ctext and len(counter_quotes) < 4:
                            snip = _select_verbatim_snippet(ctext)
                            if snip:
                                counter_quotes.append({'quote': snip, 'paper_id': pid})
                                counter_locations.append({'paper_id': pid})

        # Fallback explicit probe statements so all 6 probes are always explicitly reasoned about (never silently empty)
        if not alternative_explanations:
            if study_type in ('observational', 'cohort', 'case_study'):
                alternative_explanations.append(f'研究类型为 {study_type}，存在未测混杂因素与选择偏倚等替代解释，尚不足以确立因果。')
            elif not paragraphs and not papers:
                alternative_explanations.append('缺少原始稿件正文与实验数据，无法排除任何替代解释（证据不足）。')
            else:
                alternative_explanations.append('未在当前提交材料中发现明确替代机制冲突，但仍需结合未提交的原始实验日志排除隐性混杂与选择偏倚。')

        if not overlooked_boundaries:
            overlooked_boundaries.append(
                f'当前结论的适用范围受限于已提交材料的学科语境（{discipline}）、样本覆盖与实验设定，向外推广须先验证边界条件。'
            )

        if not false_positive_risks:
            false_positive_risks.append(
                '需核查是否存在多重假设检验未校正、亚组事后筛选或小样本偶然效应带来的假阳性风险，同时防范规则引擎对限定词子集的误报。'
            )

        # True evidence independence audit across ALL participating experts/opinions!
        independence_audit = audit_expert_independence_v2(initial_ops, papers=papers)

        stage_2 = {
            'stage': 'stage_2_independent_counter_review',
            'label_zh': '独立反方审查',
            'proponent_verdict_hidden': True,
            'counter_probes': {
                'alternative_explanations': alternative_explanations,
                'condition_population_method_differences': condition_pop_method_diffs,
                'overlooked_boundary_conditions': overlooked_boundaries,
                'false_positive_risk': false_positive_risks,
                'refuting_or_qualifying_counter_evidence': refuting_counter_evidence,
                'evidence_independence_audit': independence_audit,
            },
            'counter_evidence_sufficient_to_refute_or_qualify': bool(refuting_counter_evidence),
            'counter_quotes': counter_quotes,
            'counter_locations': counter_locations,
            'counter_sources': counter_sources,
        }

        # ------------------------------------------------------------------
        # Stage 3: Evidence Cross-Verification (Verbatim Locator Verification)
        # ------------------------------------------------------------------
        verified_items: list[dict[str, Any]] = []
        rejected_items: list[dict[str, Any]] = []
        validated_initial_ops: list[dict[str, Any]] = []

        for op in initial_ops:
            vres = validate_expert_output_v2(op, doc, extra_sources=existing_evidence)
            _count_tool(1)
            san = vres['sanitized_output'] if isinstance(vres.get('sanitized_output'), dict) else op
            validated_initial_ops.append(san)
            for vq in _as_list(san.get('direct_quotes')):
                verified_items.append({'expert_id': op.get('expert_id'), **vq})
            for rq in _as_list(vres.get('quarantined_quotes')):
                rejected_items.append({
                    'expert_id': op.get('expert_id'),
                    'kind': 'quote_rejected',
                    'locator_status': 'locator_unverified',
                    **rq,
                })
            for ul in _as_list(vres.get('unverified_locators')):
                rejected_items.append({
                    'expert_id': op.get('expert_id'),
                    'kind': 'locator_rejected',
                    'locator_status': 'locator_unverified',
                    **ul,
                })

        # Also verify Stage 2's own counter-review quotes verbatim!
        verified_counter_quotes: list[dict[str, Any]] = []
        for cq in counter_quotes:
            vres = verify_verbatim_quote_v2(
                doc,
                cq.get('quote', ''),
                {k: v for k, v in cq.items() if k != 'quote'},
                extra_sources=existing_evidence,
            )
            if vres.get('verified'):
                verified_counter_quotes.append({
                    'quote': vres['quote'],
                    'locator': vres.get('locator', {}),
                    'verified': True,
                    'locator_status': 'verified_verbatim',
                })
                verified_items.append({'expert_id': 'independent_counter_reviewer', **verified_counter_quotes[-1]})
            else:
                rejected_items.append({
                    'expert_id': 'independent_counter_reviewer',
                    'kind': 'counter_quote_rejected',
                    'locator_status': 'locator_unverified',
                    **vres,
                })

        stage_3 = {
            'stage': 'stage_3_evidence_cross_verification',
            'label_zh': '证据交叉核验',
            'total_quotes_checked': len(verified_items) + len(rejected_items),
            'verified_count': len(verified_items),
            'rejected_count': len(rejected_items),
            'all_quotes_verified': len(rejected_items) == 0,
            'verified_evidence': verified_items,
            'rejected_evidence': rejected_items,
            'unverified_status_tag': 'locator_unverified' if rejected_items else 'all_locators_verified',
        }

        # ------------------------------------------------------------------
        # Stage 4: Conflict Explanation (real_contradiction / contextual_difference / insufficient_evidence)
        # ------------------------------------------------------------------
        conflicts: list[dict[str, Any]] = []

        for diff in condition_pop_method_diffs:
            conflicts.append({
                'conflict_id': f'cex_{len(conflicts) + 1:02d}',
                'conflict_category': 'contextual_difference',
                'sub_type': diff['conflict_class'],
                'topic': f"{diff['paper_a_id']} vs {diff['paper_b_id']} 语境差异",
                'explanation': diff['explanation'],
            })

        for ce in refuting_counter_evidence:
            if ce.get('kind') in ('deterministic_finding', 'statistical_formula_conflict', 'computed_accuracy_mismatch', 'cross_paper_true_conflict'):
                conflicts.append({
                    'conflict_id': f'cex_{len(conflicts) + 1:02d}',
                    'conflict_category': 'real_contradiction',
                    'sub_type': ce.get('kind'),
                    'topic': str(ce.get('title') or ce.get('code') or ce.get('kind')),
                    'explanation': str(ce.get('detail') or ''),
                })
            else:
                conflicts.append({
                    'conflict_id': f'cex_{len(conflicts) + 1:02d}',
                    'conflict_category': 'real_contradiction',
                    'sub_type': ce.get('kind'),
                    'topic': '主张强度与证据边界矛盾',
                    'explanation': str(ce.get('detail') or ''),
                })

        # Check explicit stance disagreement across validated initial opinions (e.g. Pro vs Con)
        stances = {_classify_opinion_stance(o) for o in validated_initial_ops}
        if 'proponent' in stances and 'counter' in stances and not any(c.get('sub_type') == 'proponent_vs_counter_opinions' for c in conflicts):
            cat = 'contextual_difference' if condition_pop_method_diffs and not refuting_counter_evidence else 'real_contradiction'
            conflicts.append({
                'conflict_id': f'cex_{len(conflicts) + 1:02d}',
                'conflict_category': cat,
                'sub_type': 'proponent_vs_counter_opinions',
                'topic': '正反双方观点冲突',
                'explanation': (
                    '正方与反方基于各自证据提出对立立场；'
                    + ('已检出跨研究语境差异，需区分适用条件而非简单判错。' if cat == 'contextual_difference' else '双方主张存在实质性张力，需结合原始证据与人工复核裁定。')
                ),
            })

        if rejected_items:
            conflicts.append({
                'conflict_id': f'cex_{len(conflicts) + 1:02d}',
                'conflict_category': 'insufficient_evidence',
                'sub_type': 'locator_unverified',
                'topic': '未落地或伪造引文被拦截',
                'explanation': f'共拦截 {len(rejected_items)} 条无法在原稿逐字定位的引文或页码（locator_unverified），对应论点缺乏有效证据支撑。',
            })

        if (not paragraphs and not papers) or (not verified_items and not refuting_counter_evidence and not condition_pop_method_diffs):
            conflicts.append({
                'conflict_id': f'cex_{len(conflicts) + 1:02d}',
                'conflict_category': 'insufficient_evidence',
                'sub_type': 'missing_verifiable_evidence',
                'topic': '原始材料与可核验依据不足',
                'explanation': '当前未提供足够的可逐字定位稿件正文、逐行实验数据或全文证据，无法形成确证性结论。',
            })

        cat_counts = Counter(c['conflict_category'] for c in conflicts)
        stage_4 = {
            'stage': 'stage_4_conflict_explanation',
            'label_zh': '冲突解释',
            'conflicts': conflicts,
            'summary': {
                'real_contradiction_count': cat_counts.get('real_contradiction', 0),
                'contextual_difference_count': cat_counts.get('contextual_difference', 0),
                'insufficient_evidence_count': cat_counts.get('insufficient_evidence', 0),
                'dominant_category': (
                    'real_contradiction' if cat_counts.get('real_contradiction') else (
                        'contextual_difference' if cat_counts.get('contextual_difference') else (
                            'insufficient_evidence' if cat_counts.get('insufficient_evidence') else 'none_detected'
                        )
                    )
                ),
            },
        }

        # Build the 13-field structured expert output for `independent_counter_reviewer`
        counter_support_args: list[str] = []
        counter_con_args: list[str] = []
        if refuting_counter_evidence:
            for item in refuting_counter_evidence[:4]:
                counter_con_args.append(f"[{item.get('kind')}] {item.get('detail') or item.get('title')}")
        if condition_pop_method_diffs:
            for d in condition_pop_method_diffs[:3]:
                counter_con_args.append(f"语境差异（{d['conflict_class']}）：{d['explanation']}")
        if alternative_explanations:
            counter_con_args.append(f"替代解释：{alternative_explanations[0]}")
        if not independence_audit['independence_verified']:
            counter_con_args.append(
                f"独立性防伪审计：{INDEPENDENCE_INSUFFICIENT_LABEL}（{'; '.join(independence_audit['pseudo_independence_reasons'][:2])}）"
            )
        if not refuting_counter_evidence and not condition_pop_method_diffs and verified_counter_quotes:
            counter_support_args.append('独立重审原始稿件未检出直接反驳性确定性冲突，但仍保留替代解释与边界限制提示。')

        counter_limitations = [
            f"独立性审计结论：{independence_audit['independence_label_zh']}。",
            '反方审查运行于离线确定性边界内，未执行外部实验复现或付费墙全文获取。',
        ]
        if rejected_items:
            counter_limitations.append(f'交叉核验共拦截 {len(rejected_items)} 条未落地引文/定位（locator_unverified）。')

        counter_stance = (
            'insufficient'
            if (not paragraphs and not papers)
            else ('counter' if (refuting_counter_evidence or condition_pop_method_diffs or not independence_audit['independence_verified']) else 'proponent')
        )
        counter_expert_output: dict[str, Any] = {
            'task_id': task_id,
            'expert_id': 'independent_counter_reviewer',
            'expert_role': EXPERT_ROLES_V2['independent_counter_reviewer'].role_name_zh,
            'stance': counter_stance,
            'source_evidence': counter_sources,
            'direct_quotes': verified_counter_quotes,
            'evidence_locations': counter_locations[: len(verified_counter_quotes) + 4] if counter_locations else [],
            'supporting_arguments': counter_support_args,
            'counterarguments': counter_con_args,
            'uncertainty': (
                f"独立性状态={independence_audit['independence_status']}（{independence_audit['independence_label_zh']}）；"
                f"检出真实矛盾 {cat_counts.get('real_contradiction', 0)} 项、语境差异 {cat_counts.get('contextual_difference', 0)} 项、"
                f"证据不足 {cat_counts.get('insufficient_evidence', 0)} 项。"
            ),
            'limitations': counter_limitations,
            'confidence': 0.72 if (verified_counter_quotes and (refuting_counter_evidence or condition_pop_method_diffs)) else (0.35 if not paragraphs and not papers else 0.58),
            'recommended_action': (
                '请作者逐项回应反方提出的替代解释、边界条件与证据冲突，并在未获得独立多源核验前避免将同源结论视为独立共识。'
            ),
            'requires_human_review': True,
            'provenance': {
                'execution_mode': 'offline_deterministic',
                'model_backend': 'offline_deterministic',
                'rule_family': 'lunheng_counter_review_v8',
                'evidence_sources': [s.get('source_id') for s in counter_sources if s.get('source_id')],
                'evidence_hashes': [s.get('evidence_hash') for s in counter_sources if s.get('evidence_hash')],
            },
        }
        # Validate our own output strictly through validate_expert_output_v2!
        self_val = validate_expert_output_v2(counter_expert_output, doc, extra_sources=existing_evidence)
        counter_expert_output = self_val['sanitized_output']

        # Re-audit independence INCLUDING counter-reviewer alongside initial experts so full panel independence is truthful
        all_panel_ops = validated_initial_ops + [counter_expert_output]
        full_independence_audit = audit_expert_independence_v2(all_panel_ops, papers=papers)
        # Preserve stricter result if either initial-only or full-panel detected non-independence
        if not independence_audit['independence_verified'] and full_independence_audit['independence_verified']:
            effective_independence = independence_audit
        elif not full_independence_audit['independence_verified']:
            effective_independence = full_independence_audit
        else:
            effective_independence = independence_audit

        # ------------------------------------------------------------------
        # Stage 5: Adjudication & Uncertainty Explanation (Non-Majority-Vote)
        # ------------------------------------------------------------------
        adjudication = adjudicate_expert_conflicts_v2(
            all_panel_ops,
            independence_audit=effective_independence,
            conflict_explanations=conflicts,
            document=doc,
            papers=papers,
        )
        stage_5 = {
            'stage': 'stage_5_adjudication_and_uncertainty',
            'label_zh': '裁决与不确定性说明',
            'adjudication': adjudication,
            'uncertainty_summary': (
                f"最终裁决状态：{adjudication['status']}；"
                f"独立性结论：{effective_independence['independence_label_zh']}；"
                f"未决关键问题 {len(adjudication['unresolved_key_questions'])} 项；"
                f"须作者确认 {len(adjudication['author_confirmation_required'])} 项；"
                f"须外部专家复核 {len(adjudication['external_specialist_required'])} 项。"
            ),
            'requires_human_review': bool(adjudication['requires_human_review']),
        }

        return {
            'schema': SCHEMA_COUNTER_REVIEW_V2,
            'task_id': task_id,
            'stages_completed': list(COUNTER_REVIEW_STAGES_V2),
            'stage_1_initial_analysis': stage_1,
            'stage_2_independent_counter_review': stage_2,
            'stage_3_evidence_cross_verification': stage_3,
            'stage_4_conflict_explanation': stage_4,
            'stage_5_adjudication_and_uncertainty': stage_5,
            'independence_verified': bool(effective_independence['independence_verified']),
            'independence_status': effective_independence['independence_status'],
            'independence_label_zh': effective_independence['independence_label_zh'],
            'independence_audit': effective_independence,
            'counter_reviewer_output': counter_expert_output,
            'adjudication': adjudication,
            'requires_human_review': True,
        }


def run_independent_counter_review_v2(
    *,
    task_id: str = '',
    research_question: str = '',
    document: dict[str, Any] | None = None,
    existing_evidence: Any = None,
    initial_expert_outputs: list[dict[str, Any]] | None = None,
    discipline: str = 'general',
    study_type: str = 'unspecified',
    risk_level: str = 'high',
) -> dict[str, Any]:
    """Public entry point for the 5-stage Independent Counter-Review Engine."""
    tid = task_id or f'cr_{uuid4().hex[:12]}'
    return IndependentCounterReviewEngine().run(
        task_id=tid,
        research_question=research_question,
        document=document,
        existing_evidence=existing_evidence,
        initial_expert_outputs=initial_expert_outputs,
        discipline=discipline,
        study_type=study_type,
        risk_level=risk_level,
    )


# ---------------------------------------------------------------------------
# Individual Scientific Expert Executors (Reusing Real LunHeng Engines)
# ---------------------------------------------------------------------------

def _run_single_expert_deterministic(
    expert_id: str,
    *,
    task_id: str,
    research_question: str,
    document: dict[str, Any] | None,
    discipline: str,
    study_type: str,
    existing_evidence: Any,
    risk_level: str,
    upstream_outputs: list[dict[str, Any]],
    counter_review_holder: list[dict[str, Any]],
    cache_db_path: str | Path | None = None,
) -> tuple[dict[str, Any], int, list[dict[str, Any]]]:
    """Execute one formal scientific expert using real LunHeng deterministic engines.

    Returns `(validated_13_field_output, real_tool_calls_count, escalation_signals)`.
    """
    contract = EXPERT_ROLES_V2[expert_id]
    doc = _as_dict(document)
    paragraphs = _extract_paragraphs(doc)
    papers = _extract_papers(doc, existing_evidence)
    compat_doc, has_raw_rows = _make_engine_compatible_doc(doc)
    doc_hash = _sha256_obj(doc) if doc else 'empty_doc'

    tool_calls = 0
    escalation_signals: list[dict[str, Any]] = []
    source_evidence: list[dict[str, Any]] = []
    direct_quotes: list[dict[str, Any]] = []
    evidence_locations: list[dict[str, Any]] = []
    supporting_args: list[str] = []
    counter_args: list[str] = []
    limitations: list[str] = []
    tools_invoked: list[str] = []
    stance = 'proponent'
    confidence = 0.65
    recommended_action = '请作者核查证据锚点并在必要时补充说明。'
    requires_human_review = risk_level in ('high', 'critical')
    uncertainty = '离线确定性核查基于当前提交材料，未验证材料之外的实验执行细节。'

    def _add_para_quote(pid: str) -> None:
        para = next((p for p in paragraphs if p['id'] == pid), None)
        if not para:
            return
        snip = _select_verbatim_snippet(para['text'])
        if snip and not any(q.get('quote') == snip and q.get('paragraph_id') == pid for q in direct_quotes):
            direct_quotes.append({'quote': snip, 'paragraph_id': pid})
        if not any(loc.get('paragraph_id') == pid for loc in evidence_locations):
            evidence_locations.append({'paragraph_id': pid, **({'page': para['page']} if para.get('page') is not None else {})})

    # ------------------------------------------------------------------
    # 7. independent_counter_reviewer
    # ------------------------------------------------------------------
    if expert_id == 'independent_counter_reviewer':
        tc = [0]
        cr = IndependentCounterReviewEngine().run(
            task_id=task_id,
            research_question=research_question,
            document=doc,
            existing_evidence=existing_evidence,
            initial_expert_outputs=upstream_outputs,
            discipline=discipline,
            study_type=study_type,
            risk_level=risk_level,
            tool_call_counter=tc,
        )
        counter_review_holder.append(cr)
        return cr['counter_reviewer_output'], max(1, tc[0]), []

    # ------------------------------------------------------------------
    # 1. research_design_expert
    # ------------------------------------------------------------------
    if expert_id == 'research_design_expert':
        if compat_doc is None and not papers:
            stance = 'insufficient'
            confidence = 0.2
            uncertainty = '未提供包含正文段落的稿件或研究设计记录，无法评估实验设计效度。'
            limitations.append('缺少稿件方法学段落与数据集划分记录（insufficient_evidence）。')
            recommended_action = '请补充研究方法、对照组设置与数据划分描述后再执行研究设计审查。'
            requires_human_review = True
        else:
            if compat_doc is not None:
                from prototype.deep_quality_engine import analyze_claim_strength, audit_reproducibility_gaps
                from prototype.engine import review as run_engine_review

                rev = run_engine_review(compat_doc)
                tool_calls += 1
                tools_invoked.append('engine.review')

                claim_res = analyze_claim_strength(compat_doc, review=rev)
                tool_calls += 1
                tools_invoked.append('deep_quality_engine.analyze_claim_strength')

                repro_res = audit_reproducibility_gaps(compat_doc)
                tool_calls += 1
                tools_invoked.append('deep_quality_engine.audit_reproducibility_gaps')

                source_evidence.append({
                    'source_id': f'manuscript:{doc_hash[:12]}',
                    'source_type': 'manuscript_design_audit',
                    'quality_tier': 'computed_facts' if has_raw_rows else 'manuscript_verbatim',
                    'evidence_hash': doc_hash,
                })

                # Check split overlap / scope overclaim from engine.review
                for f in _as_list(rev.get('findings')):
                    if not isinstance(f, dict) or f.get('status') != 'confirmed':
                        continue
                    code = str(f.get('code') or '')
                    if any(k in code.lower() for k in ('leak', 'overlap', 'split', 'scope')):
                        counter_args.append(f"[engine.review:{code}] {f.get('title')}: {f.get('detail') or f.get('summary') or ''}")
                        escalation_signals.append({
                            'source_expert': expert_id,
                            'signal_type': 'design_or_leakage_conflict',
                            'code': code,
                            'detail': f.get('title') or code,
                        })
                        requires_human_review = True
                        for anc in _as_list(f.get('anchors')):
                            if isinstance(anc, dict) and anc.get('paragraph_id'):
                                _add_para_quote(str(anc['paragraph_id']))

                for item in _as_list(claim_res.get('items')):
                    if not isinstance(item, dict):
                        continue
                    rtype = str(item.get('risk_type') or '')
                    pid = str(item.get('locator') or '')
                    _add_para_quote(pid)
                    counter_args.append(f"[{rtype}] {item.get('risk_reason')}")
                    if rtype in ('correlation_as_causation', 'observational_causal_language', 'limitation_conclusion_conflict'):
                        escalation_signals.append({
                            'source_expert': expert_id,
                            'signal_type': 'unbacked_causal_leap',
                            'code': rtype,
                            'locator': pid,
                            'detail': item.get('risk_reason') or rtype,
                        })
                        requires_human_review = True

                open_gaps = [g for g in _as_list(repro_res.get('actionable_gaps')) if isinstance(g, dict) and g.get('severity') == 'high']
                if open_gaps:
                    limitations.append(f'检出 {len(open_gaps)} 项高优先级实验可复现性缺口（如：{open_gaps[0].get("facet_label") or open_gaps[0].get("facet_id")}）。')
                if not counter_args:
                    supporting_args.append(f'研究设计规则与主张强度核查未发现明确划分泄漏或因果越界（study_type={study_type}）。')
                    stance = 'proponent'
                    confidence = 0.74
                else:
                    stance = 'counter'
                    confidence = 0.8
                    recommended_action = '请修正研究设计/数据划分隐患，并将结论措辞严格限定于实验设计可支撑的因果与外推边界内。'

                if not direct_quotes and paragraphs:
                    _add_para_quote(paragraphs[0]['id'])

            limitations.append('本审查仅核查材料已陈述的设计逻辑，无法验证未上传的原始实验执行过程。')

    # ------------------------------------------------------------------
    # 2. statistical_methodology_expert
    # ------------------------------------------------------------------
    elif expert_id == 'statistical_methodology_expert':
        if compat_doc is None:
            stance = 'insufficient'
            confidence = 0.2
            uncertainty = '未提供包含数值报告或逐行测试记录的稿件，无法进行统计复算。'
            limitations.append('缺少逐行原始数据及报告统计量（requires_raw_data）。')
            recommended_action = '请提供完整统计摘要（样本量、均值/SD/SE、95% CI、p 值）及逐行测试数据。'
            requires_human_review = True
        else:
            from prototype.computed_facts import compute_facts
            from prototype.deep_quality_engine import audit_statistical_reporting
            from prototype.engine import review as run_engine_review

            rev = run_engine_review(compat_doc)
            tool_calls += 1
            tools_invoked.append('engine.review')

            cf = compute_facts(compat_doc)
            tool_calls += 1
            tools_invoked.append('computed_facts.compute_facts')

            stat_res = audit_statistical_reporting(compat_doc, review=rev)
            tool_calls += 1
            tools_invoked.append('deep_quality_engine.audit_statistical_reporting')

            source_evidence.append({
                'source_id': f'manuscript:{doc_hash[:12]}',
                'source_type': 'statistical_audit',
                'quality_tier': 'computed_facts' if has_raw_rows else 'manuscript_verbatim',
                'facts_hash': cf.get('facts_hash'),
                'evidence_hash': doc_hash,
            })

            # Check computed accuracy compatibility
            acc_cmp = next((f for f in _as_list(cf.get('facts')) if isinstance(f, dict) and f.get('id') == 'accuracy.reported_comparison'), None)
            if acc_cmp and acc_cmp.get('compatible') is False:
                counter_args.append(
                    f"[directly_recomputable] 逐行测试集复算准确率 {acc_cmp.get('actual_percent')}% 与报告值 {acc_cmp.get('reported_percent')}% 不一致。"
                )
                escalation_signals.append({
                    'source_expert': expert_id,
                    'signal_type': 'statistical_recomputation_conflict',
                    'code': 'accuracy_mismatch',
                    'detail': counter_args[-1],
                })
                requires_human_review = True
            elif acc_cmp and acc_cmp.get('compatible') is True:
                supporting_args.append(
                    f"[directly_recomputable] 逐行测试集复算准确率 {acc_cmp.get('actual_percent')}% 与稿件报告值相容。"
                )

            stat_checks = _as_list(stat_res.get('checks'))
            conflicts = [c for c in stat_checks if isinstance(c, dict) and c.get('status') == 'conflict']
            needs_raw = [c for c in stat_checks if isinstance(c, dict) and c.get('verification_boundary') == 'requires_raw_data']
            bio_rev = [c for c in stat_checks if isinstance(c, dict) and c.get('verification_boundary') == 'requires_biostatistician_review']

            for c in conflicts:
                pid = str(c.get('locator') or '')
                _add_para_quote(pid)
                counter_args.append(f"[{c.get('verification_boundary')}] {c.get('detail')}")
                escalation_signals.append({
                    'source_expert': expert_id,
                    'signal_type': 'statistical_formula_conflict',
                    'code': str(c.get('check_type') or 'stat_conflict'),
                    'locator': pid,
                    'detail': str(c.get('detail') or ''),
                })
                requires_human_review = True

            if needs_raw:
                limitations.append(f'共 {len(needs_raw)} 项统计核查标记为 requires_raw_data（缺少个体级原始数据，未执行原始分布复算）。')
            if bio_rev:
                limitations.append(f'共 {len(bio_rev)} 项复杂统计设计需生物统计专家复核（requires_biostatistician_review）。')
                requires_human_review = True

            if not conflicts and not counter_args:
                if stat_checks or has_raw_rows:
                    supporting_args.append(f'统计一致性核查共检视 {len(stat_checks)} 项，未检出可直接复算的公式矛盾。')
                    stance = 'proponent'
                    confidence = 0.78 if has_raw_rows else 0.62
                else:
                    stance = 'insufficient'
                    confidence = 0.3
                    uncertainty = '稿件未包含可复算的逐行数据或完整统计三元组（N/SD/SE/CI/p），仅完成形式扫描。'
                    limitations.append('缺少原始数据或可复算统计量（requires_raw_data）。')
                    requires_human_review = True
            else:
                stance = 'counter'
                confidence = 0.86
                recommended_action = '请核对并修正已检出的可直接复算统计冲突，并针对 requires_raw_data 项补充原始数据或验证脚本。'

            if not direct_quotes and paragraphs:
                # Pick first paragraph containing a number or first paragraph overall
                num_p = next((p for p in paragraphs if re.search(r'\d', p.get('text', ''))), paragraphs[0])
                _add_para_quote(num_p['id'])

    # ------------------------------------------------------------------
    # 3. literature_citation_expert
    # ------------------------------------------------------------------
    elif expert_id == 'literature_citation_expert':
        refs = _as_list(doc.get('references'))
        if not refs and not papers:
            stance = 'insufficient'
            confidence = 0.25
            uncertainty = '稿件未提供参考文献列表，且未附带跨论文证据包，无法开展引文与跨文献核查。'
            limitations.append('缺少参考文献与跨论文语料（insufficient_evidence）。')
            recommended_action = '请补充规范参考文献（含 DOI / arXiv ID / PMCID）或相关文献证据包。'
            requires_human_review = True
        else:
            # Reuse OpenResearchRouter strictly offline (allow_network=False) with local snapshot
            if refs:
                from prototype.open_research_adapter import DEFAULT_SNAPSHOT_PATH, OpenResearchRouter

                router = OpenResearchRouter(snapshot_path=DEFAULT_SNAPSHOT_PATH, cache_db_path=cache_db_path)
                metadata_only_cnt = 0
                fulltext_cnt = 0
                for ref in refs[:6]:
                    if not isinstance(ref, dict):
                        continue
                    ident = str(ref.get('doi') or ref.get('arxiv_id') or ref.get('pmcid') or '').strip()
                    rid = str(ref.get('id') or 'R?')
                    if ident:
                        rec = router.fetch_record(ident, allow_network=False)
                        tool_calls += 1
                        if 'open_research_adapter.OpenResearchRouter' not in tools_invoked:
                            tools_invoked.append('open_research_adapter.OpenResearchRouter')
                        al = str(rec.get('access_level') or 'metadata_only')
                        can_ft = bool(rec.get('can_verify_fulltext', False))
                        source_evidence.append({
                            'source_id': f'ref:{ident}',
                            'reference_id': rid,
                            'access_level': al,
                            'can_verify_fulltext': can_ft,
                            'quality_tier': al,
                            'evidence_hash': _sha256_text(f'{rid}:{ident}:{al}'),
                        })
                        if can_ft:
                            fulltext_cnt += 1
                            supporting_args.append(f'文献 {rid}（{ident}）在本地开放快照中具备全文可核验权限（{al}）。')
                        else:
                            metadata_only_cnt += 1
                            limitations.append(f'文献 {rid}（{ident}）当前权限为 {al}（can_verify_fulltext=False），不可据此断言全文支持关系。')
                    else:
                        metadata_only_cnt += 1
                        source_evidence.append({
                            'source_id': f'ref:{rid}',
                            'reference_id': rid,
                            'access_level': str(ref.get('access') or 'metadata_only'),
                            'can_verify_fulltext': False,
                            'quality_tier': 'metadata_only',
                            'evidence_hash': _sha256_obj(ref),
                        })
                    if ref.get('paragraph_id'):
                        _add_para_quote(str(ref['paragraph_id']))
                    elif ref.get('title') and len(str(ref['title'])) >= MIN_VERBATIM_QUOTE_CHARS:
                        direct_quotes.append({'quote': _select_verbatim_snippet(str(ref['title'])), 'reference_id': rid})
                        evidence_locations.append({'reference_id': rid})

                if metadata_only_cnt > 0:
                    requires_human_review = True
                    uncertainty = f'共核查 {len(refs)} 条参考文献，其中 {fulltext_cnt} 条具备开放全文、{metadata_only_cnt} 条仅元数据/摘要或未检索全文。'

            # Reuse cross_paper_network_v2 when 2+ papers exist!
            if len(papers) >= 2:
                from prototype.cross_paper_network_v2 import build_evidence_network_v2

                net = build_evidence_network_v2({'papers': papers})
                tool_calls += 1
                tools_invoked.append('cross_paper_network_v2.build_evidence_network_v2')

                for p in papers:
                    pid = str(p.get('paper_id') or '')
                    source_evidence.append({
                        'source_id': f'paper:{pid}',
                        'paper_id': pid,
                        'quality_tier': str(p.get('access_level') or 'open_fulltext'),
                        'evidence_hash': _sha256_obj(p),
                    })
                    ctext = str(p.get('claim_text') or p.get('result_text') or '')
                    if ctext and len(direct_quotes) < 4:
                        direct_quotes.append({'quote': _select_verbatim_snippet(ctext), 'paper_id': pid})
                        evidence_locations.append({'paper_id': pid})

                net_conflicts = _as_list(net.get('conflicts'))
                indep_res = _as_dict(net.get('independence_analysis'))
                indep_sum = _as_dict(indep_res.get('summary'))
                meta_overlaps = _as_list(net.get('meta_analysis_overlaps'))
                v_shifts = _as_list(_as_dict(net.get('version_comparisons')).get('shifts'))

                for cf_item in net_conflicts:
                    if not isinstance(cf_item, dict):
                        continue
                    ccls = str(cf_item.get('conflict_class') or '')
                    if ccls == 'true_evidence_conflict':
                        counter_args.append(f"[true_evidence_conflict] {cf_item.get('explanation')}")
                        escalation_signals.append({
                            'source_expert': expert_id,
                            'signal_type': 'cross_paper_true_conflict',
                            'code': ccls,
                            'detail': str(cf_item.get('explanation') or ''),
                        })
                    elif ccls in ('condition_difference', 'population_difference', 'method_difference', 'statistical_definition_difference'):
                        supporting_args.append(f"跨论文差异归因于语境差异（{ccls}），非必然研究错误：{cf_item.get('explanation')}")
                    else:
                        limitations.append(f'跨论文可比语境不足（indeterminate）：{cf_item.get("explanation")}')

                if int(indep_sum.get('non_independent_pairs') or 0) > 0:
                    counter_args.append(
                        f"检出 {indep_sum['non_independent_pairs']} 对非独立/同源研究（有效独立源区间 [{indep_sum.get('effective_independent_sources_min')}, {indep_sum.get('effective_independent_sources_max')}]），禁止重复计数。"
                    )
                    escalation_signals.append({
                        'source_expert': expert_id,
                        'signal_type': 'shared_source_dependency',
                        'code': 'non_independent_sources',
                        'detail': counter_args[-1],
                    })
                if meta_overlaps:
                    counter_args.append(f'检出 {len(meta_overlaps)} 项荟萃分析与原始研究重叠，禁止重复计为独立证据。')
                if v_shifts:
                    counter_args.append(f'检出 {len(v_shifts)} 项同研究跨版本数值漂移。')

                requires_human_review = True

            if counter_args:
                stance = 'counter'
                confidence = 0.8
                recommended_action = '请核对跨论文冲突归因、去重共享数据源文献，并对仅元数据/摘要引文补充全文核验。'
            elif supporting_args:
                stance = 'proponent'
                confidence = 0.68
            else:
                stance = 'insufficient'
                confidence = 0.4
                recommended_action = '现有参考文献均处于 metadata_only/abstract_only 边界，须作者人工核验原文全文支持关系。'

    # ------------------------------------------------------------------
    # 4. data_figure_expert
    # ------------------------------------------------------------------
    elif expert_id == 'data_figure_expert':
        figs = _as_list(doc.get('figures'))
        has_tables = bool(_as_list(doc.get('tables')) or _as_list(_as_dict(doc.get('manuscript')).get('tables')))
        if not figs and not has_tables and not paragraphs:
            stance = 'insufficient'
            confidence = 0.2
            uncertainty = '未提供科学图表或表格材料，无法开展多模态图表与表文一致性审计。'
            limitations.append('缺少图表文件与表格数据（insufficient_evidence）。')
            recommended_action = '请上传科学图表（SVG/PNG/PDF）或结构化表格后再行核查。'
            requires_human_review = True
        else:
            if figs:
                from prototype.multimodal_figure_v2 import analyze_manuscript_figures_v2, assert_provenance_invariants

                # Resolve relative path base cleanly (DEMO_ROOT if path starts with prototype/, else V8_FIGURES_DIR)
                first_path = str(_as_dict(figs[0]).get('path') or _as_dict(figs[0]).get('fixture_file') or '')
                base_dir = DEMO_ROOT if first_path.replace('\\', '/').startswith('prototype/') else V8_FIGURES_DIR
                fig_doc = copy.deepcopy(doc)
                if 'manuscript' not in fig_doc:
                    fig_doc['manuscript'] = {'title': 'Figure Document', 'paragraphs': []}
                fig_res = analyze_manuscript_figures_v2(fig_doc, base_dir=base_dir)
                tool_calls += 1
                tools_invoked.append('multimodal_figure_v2.analyze_manuscript_figures_v2')

                analyzed_figs = _as_list(fig_res.get('figures'))
                joint = _as_dict(fig_res.get('joint_reasoning'))
                conflicts = _as_list(joint.get('conflicts'))

                for af in analyzed_figs:
                    if not isinstance(af, dict):
                        continue
                    assert_provenance_invariants(af)
                    fid = str(af.get('figure_id') or 'FIG-1')
                    ctype = str(af.get('chart_type') or 'unknown')
                    rec_status = str(af.get('recognition_status') or 'unreliable')
                    prov_tier = str(af.get('primary_provenance_tier') or af.get('numeric_provenance_tier') or 'pixel_estimated')
                    source_evidence.append({
                        'source_id': f'figure:{fid}',
                        'figure_id': fid,
                        'chart_type': ctype,
                        'provenance_tier': prov_tier,
                        'quality_tier': prov_tier,
                        'evidence_hash': _sha256_text(f'{fid}:{ctype}:{prov_tier}'),
                    })
                    cap = str(af.get('caption') or '')
                    if cap and len(cap.strip()) >= MIN_VERBATIM_QUOTE_CHARS:
                        direct_quotes.append({'quote': _select_verbatim_snippet(cap), 'figure_id': fid})
                        evidence_locations.append({'figure_id': fid})
                    if rec_status != 'reliable' or ctype == 'unreadable_or_low_res':
                        limitations.append(f'图表 {fid} 识别状态为 {rec_status}（chart_type={ctype}），需人工核查，未强行反推数值。')
                        requires_human_review = True
                    else:
                        supporting_args.append(f'图表 {fid} 识别为 {ctype}（溯源等级={prov_tier}，已通过非原始数据不变量检查）。')
                    if prov_tier in ('pixel_estimated', 'ocr_extracted', 'model_inferred'):
                        limitations.append(f'图表 {fid} 数值溯源为 {prov_tier}，严禁冒充原始实验数据，须人工复核误差区间。')
                        requires_human_review = True

                for cf_item in conflicts:
                    if not isinstance(cf_item, dict):
                        continue
                    ccls = str(cf_item.get('conflict_class') or 'numeric_conflict')
                    counter_args.append(f"[multimodal:{ccls}] {cf_item.get('explanation') or cf_item.get('summary') or ccls}")
                    pid = str(cf_item.get('paragraph_id') or _as_dict(cf_item.get('locator')).get('paragraph_id') or '')
                    if pid:
                        _add_para_quote(pid)
                    escalation_signals.append({
                        'source_expert': expert_id,
                        'signal_type': 'figure_text_conflict',
                        'code': ccls,
                        'detail': counter_args[-1],
                    })
                    requires_human_review = True

            if compat_doc is not None:
                from prototype.deep_quality_engine import run_deep_quality_audit

                dq = run_deep_quality_audit(compat_doc)
                tool_calls += 1
                tools_invoked.append('deep_quality_engine.run_deep_quality_audit')
                areas_by_id = _as_dict(_as_dict(dq.get('consistency_12_areas')).get('areas_by_id'))
                for area_key in ('body_tables', 'body_figures'):
                    area = _as_dict(areas_by_id.get(area_key))
                    if area.get('status') == 'conflict':
                        counter_args.append(f"[{area_key}] {area.get('summary')}")
                        requires_human_review = True
                    elif area.get('status') == 'pass' and not figs:
                        supporting_args.append(f"[{area_key}] {area.get('summary')}")
                if not source_evidence:
                    source_evidence.append({
                        'source_id': f'manuscript:{doc_hash[:12]}',
                        'source_type': 'table_figure_crossref',
                        'quality_tier': 'manuscript_verbatim',
                        'evidence_hash': doc_hash,
                    })

            if not direct_quotes and paragraphs:
                fig_p = next((p for p in paragraphs if re.search(r'(fig|figure|table|图|表)', p.get('text', ''), re.I)), paragraphs[0])
                _add_para_quote(fig_p['id'])

            if counter_args:
                stance = 'counter'
                confidence = 0.82
                recommended_action = '请逐项核对图表数值、单位、样本量及正文引述的一致性，非原始数据估算项须结合原始制图数据确认。'
            elif supporting_args:
                stance = 'proponent'
                confidence = 0.76
            else:
                stance = 'insufficient'
                confidence = 0.35
                requires_human_review = True

    # ------------------------------------------------------------------
    # 5. ethics_transparency_expert
    # ------------------------------------------------------------------
    elif expert_id == 'ethics_transparency_expert':
        if compat_doc is None:
            stance = 'insufficient'
            confidence = 0.25
            uncertainty = '未提供稿件正文，无法核查伦理审查、利益冲突与数据可用性声明。'
            limitations.append('缺少稿件正文（insufficient_evidence）。')
            recommended_action = '请提交包含伦理/数据/利益冲突声明章节的完整稿件。'
            requires_human_review = True
        else:
            from prototype.submission_readiness import evaluate_submission_readiness

            readiness = evaluate_submission_readiness(compat_doc)
            tool_calls += 1
            tools_invoked.append('submission_readiness.evaluate_submission_readiness')

            source_evidence.append({
                'source_id': f'manuscript:{doc_hash[:12]}',
                'source_type': 'ethics_transparency_readiness',
                'quality_tier': 'manuscript_verbatim',
                'evidence_hash': doc_hash,
            })

            dims = {
                str(d.get('id')): d
                for d in _as_list(readiness.get('dimensions'))
                if isinstance(d, dict) and d.get('id')
            }
            target_dims = (
                ('ethics_irb_statement', '伦理与 IRB 声明'),
                ('conflict_of_interest', '利益冲突（COI）披露'),
                ('data_code_availability', '数据与代码可用性声明'),
                ('author_contributions', '作者贡献声明'),
            )
            missing_decls: list[str] = []
            present_decls: list[str] = []
            for did, label in target_dims:
                d = _as_dict(dims.get(did))
                st = str(d.get('status') or 'missing_declaration')
                for anc in _as_list(d.get('anchors')):
                    if isinstance(anc, dict) and anc.get('paragraph_id'):
                        _add_para_quote(str(anc['paragraph_id']))
                if st == 'pass':
                    present_decls.append(label)
                    supporting_args.append(f'已检出「{label}」相关披露：{d.get("detail") or "声明完整"}。')
                elif st == 'missing_declaration':
                    missing_decls.append(label)
                    counter_args.append(f'未在提交稿件中检出「{label}」（missing_declaration；仅作投稿前透明度缺口提示，不代表伦理违规）。')
                elif st == 'attention':
                    missing_decls.append(label)
                    counter_args.append(f'「{label}」需进一步完善：{d.get("detail") or "披露不完整"}。')

            if not direct_quotes and paragraphs:
                eth_p = next(
                    (p for p in paragraphs if re.search(r'(ethic|irb|consent|conflict|data\s+avail|code|伦理|知情同意|利益冲突|开源|数据可用)', p.get('text', ''), re.I)),
                    paragraphs[-1],
                )
                _add_para_quote(eth_p['id'])

            limitations.append('声明缺口提示不等于伦理违规或学术不端；系统不核验 IRB 批文真伪。')
            if missing_decls:
                stance = 'counter'
                confidence = 0.78
                uncertainty = f'共有 {len(missing_decls)} 项伦理/透明度声明未检出或待完善：{", ".join(missing_decls)}。'
                recommended_action = f'请在投稿前补齐或确认以下声明：{", ".join(missing_decls)}。'
                requires_human_review = True
            else:
                stance = 'proponent'
                confidence = 0.8
                uncertainty = '已检出核心伦理与透明度声明，仍需作者核对批号、链接有效性及目标期刊最新合规要求。'
                recommended_action = '确认伦理批件编号、数据仓库访问权限与利益冲突披露与投稿系统完全一致。'

    # ------------------------------------------------------------------
    # 6. domain_specialist_expert
    # ------------------------------------------------------------------
    elif expert_id == 'domain_specialist_expert':
        if compat_doc is None and not papers:
            stance = 'insufficient'
            confidence = 0.2
            uncertainty = f'缺少学科领域（{discipline}）相关稿件文本或对比研究材料，无法评估外部效度与适用边界。'
            limitations.append('缺少学科语境材料，须外部领域专家介入。')
            recommended_action = '请补充研究人群、实验条件与适用边界说明。'
            requires_human_review = True
        else:
            if compat_doc is not None:
                from prototype.deep_quality_engine import analyze_claim_strength

                claim_res = analyze_claim_strength(compat_doc)
                tool_calls += 1
                tools_invoked.append('deep_quality_engine.analyze_claim_strength')

                source_evidence.append({
                    'source_id': f'manuscript:{doc_hash[:12]}',
                    'source_type': f'domain_scope_audit:{discipline}',
                    'quality_tier': 'manuscript_verbatim',
                    'evidence_hash': doc_hash,
                })

                for item in _as_list(claim_res.get('items')):
                    if not isinstance(item, dict):
                        continue
                    rtype = str(item.get('risk_type') or '')
                    if rtype in ('small_sample_overgeneralization', 'stat_vs_practical_significance', 'limitation_conclusion_conflict', 'correlation_as_causation', 'observational_causal_language'):
                        pid = str(item.get('locator') or '')
                        _add_para_quote(pid)
                        counter_args.append(f"[领域边界:{rtype}] {item.get('risk_reason')}")
                        requires_human_review = True

                sites = _as_list(_as_dict(compat_doc.get('experiment')).get('sites'))
                scope = _as_dict(compat_doc.get('manuscript')).get('claim_scope')
                if scope == 'global' and len(sites) <= 1:
                    counter_args.append(f'学科适用边界提示（{discipline}）：样本仅来自 {len(sites)} 个站点，却声明全局适用（claim_scope=global）。')
                    requires_human_review = True

                if not direct_quotes and paragraphs:
                    _add_para_quote(paragraphs[-1]['id'])

            if len(papers) >= 2:
                from prototype.cross_paper_network_v2 import classify_cross_paper_conflict

                c_res = classify_cross_paper_conflict(papers[0], papers[1])
                tool_calls += 1
                tools_invoked.append('cross_paper_network_v2.classify_cross_paper_conflict')
                ccls = str(c_res.get('conflict_class') or '')
                if ccls in ('condition_difference', 'population_difference', 'method_difference', 'statistical_definition_difference'):
                    supporting_args.append(f'学科语境分析（{discipline}）：两项研究表观分歧可由 {ccls} 解释，不宜机械判为研究错误。')
                elif ccls == 'true_evidence_conflict':
                    counter_args.append(f'学科语境分析（{discipline}）：两项研究在可比条件下仍存在真实证据冲突，需领域专家深度评议。')
                    requires_human_review = True

            if not counter_args and not supporting_args:
                supporting_args.append(f'在 {discipline} 学科语境下，当前陈述的适用边界未检出明显内部越界，但外部泛化仍需领域同行复核。')

            stance = 'counter' if counter_args else 'proponent'
            confidence = 0.72 if counter_args else 0.62
            limitations.append(f'本模块仅评估材料内部陈述的 {discipline} 领域边界，前沿科学机制与临床决策须由外部领域专家（external_specialist_required）最终裁定。')
            recommended_action = '请明确限定结论适用的研究人群、实验条件与跨中心推广边界，必要时征询独立学科专家意见。'

    raw_output: dict[str, Any] = {
        'task_id': task_id,
        'expert_id': expert_id,
        'expert_role': contract.role_name_zh,
        'stance': stance,
        'source_evidence': source_evidence,
        'direct_quotes': direct_quotes,
        'evidence_locations': evidence_locations,
        'supporting_arguments': supporting_args,
        'counterarguments': counter_args,
        'uncertainty': uncertainty,
        'limitations': limitations or ['离线确定性边界：不替代同行评审。'],
        'confidence': round(float(confidence), 3),
        'recommended_action': recommended_action,
        'requires_human_review': bool(requires_human_review),
        'provenance': {
            'execution_mode': 'offline_deterministic',
            'model_backend': 'offline_deterministic',
            'rule_family': 'lunheng_deterministic_v8',
            'tools_invoked': tools_invoked,
            'evidence_sources': [s.get('source_id') for s in source_evidence if isinstance(s, dict) and s.get('source_id')],
            'evidence_hashes': [s.get('evidence_hash') for s in source_evidence if isinstance(s, dict) and s.get('evidence_hash')],
        },
    }

    val = validate_expert_output_v2(raw_output, doc, extra_sources=existing_evidence)
    return val['sanitized_output'], max(1, tool_calls) if tools_invoked else tool_calls, escalation_signals


# ---------------------------------------------------------------------------
# Dedicated SQLite WAL Persistence (ExpertRunStore)
# ---------------------------------------------------------------------------

class ExpertRunStore:
    """Dedicated SQLite WAL persistence for V8 expert runs, checkpoints, traces & idempotency."""

    def __init__(self, db_path: Path | str | None = None):
        self.db_path = Path(db_path) if db_path is not None else DEFAULT_EXPERT_DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute('PRAGMA journal_mode=WAL;')
            conn.execute('PRAGMA synchronous=NORMAL;')
            conn.execute('PRAGMA foreign_keys=ON;')
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS v8_expert_runs (
                    run_id TEXT PRIMARY KEY,
                    idempotency_key TEXT UNIQUE,
                    input_hash TEXT NOT NULL,
                    status TEXT NOT NULL,
                    execution_mode TEXT NOT NULL,
                    risk_level TEXT NOT NULL,
                    discipline TEXT NOT NULL,
                    study_type TEXT NOT NULL,
                    budget_json TEXT NOT NULL,
                    routing_json TEXT NOT NULL,
                    checkpoint_json TEXT NOT NULL,
                    result_json TEXT NOT NULL,
                    telemetry_json TEXT NOT NULL,
                    execution_count INTEGER NOT NULL DEFAULT 1,
                    replay_hits INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS v8_expert_traces (
                    trace_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT NOT NULL,
                    seq INTEGER NOT NULL,
                    event_type TEXT NOT NULL,
                    expert_id TEXT,
                    stage TEXT,
                    status TEXT NOT NULL,
                    detail_json TEXT NOT NULL,
                    elapsed_ms REAL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (run_id) REFERENCES v8_expert_runs(run_id) ON DELETE CASCADE
                )
                """
            )
            conn.execute(
                'CREATE INDEX IF NOT EXISTS idx_v8_expert_traces_run_seq ON v8_expert_traces(run_id, seq)'
            )

    def get_by_idempotency_key(self, idempotency_key: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                'SELECT * FROM v8_expert_runs WHERE idempotency_key = ?',
                (idempotency_key,),
            ).fetchone()
            return self._row_to_dict(conn, row) if row else None

    def record_idempotent_replay(self, run_id: str) -> int:
        with self._connect() as conn:
            conn.execute(
                'UPDATE v8_expert_runs SET replay_hits = replay_hits + 1, updated_at = ? WHERE run_id = ?',
                (_utc_now(), run_id),
            )
            row = conn.execute('SELECT replay_hits FROM v8_expert_runs WHERE run_id = ?', (run_id,)).fetchone()
            return int(row['replay_hits']) if row else 1

    def save_run(
        self,
        *,
        run_id: str,
        idempotency_key: str | None,
        input_hash: str,
        status: str,
        execution_mode: str,
        risk_level: str,
        discipline: str,
        study_type: str,
        budget: dict[str, Any],
        routing: dict[str, Any],
        checkpoint: dict[str, Any],
        result: dict[str, Any],
        telemetry: dict[str, Any],
        traces: list[dict[str, Any]],
    ) -> None:
        now = _utc_now()
        with self._connect() as conn:
            existing = conn.execute('SELECT run_id, created_at, execution_count FROM v8_expert_runs WHERE run_id = ?', (run_id,)).fetchone()
            if existing is None:
                conn.execute(
                    """
                    INSERT INTO v8_expert_runs (
                        run_id, idempotency_key, input_hash, status, execution_mode,
                        risk_level, discipline, study_type, budget_json, routing_json,
                        checkpoint_json, result_json, telemetry_json,
                        execution_count, replay_hits, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 0, ?, ?)
                    """,
                    (
                        run_id,
                        idempotency_key,
                        input_hash,
                        status,
                        execution_mode,
                        risk_level,
                        discipline,
                        study_type,
                        _canonical_json(budget),
                        _canonical_json(routing),
                        _canonical_json(checkpoint),
                        _canonical_json(result),
                        _canonical_json(telemetry),
                        now,
                        now,
                    ),
                )
            else:
                conn.execute(
                    """
                    UPDATE v8_expert_runs
                    SET status = ?, execution_mode = ?, routing_json = ?,
                        checkpoint_json = ?, result_json = ?, telemetry_json = ?,
                        updated_at = ?
                    WHERE run_id = ?
                    """,
                    (
                        status,
                        execution_mode,
                        _canonical_json(routing),
                        _canonical_json(checkpoint),
                        _canonical_json(result),
                        _canonical_json(telemetry),
                        now,
                        run_id,
                    ),
                )

            existing_seq_row = conn.execute(
                'SELECT COALESCE(MAX(seq), 0) AS max_seq FROM v8_expert_traces WHERE run_id = ?',
                (run_id,),
            ).fetchone()
            max_seq = int(existing_seq_row['max_seq']) if existing_seq_row else 0
            for tr in traces:
                seq = int(tr.get('seq') or 0)
                if seq > max_seq:
                    conn.execute(
                        """
                        INSERT INTO v8_expert_traces (
                            run_id, seq, event_type, expert_id, stage, status, detail_json, elapsed_ms, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            run_id,
                            seq,
                            str(tr.get('event_type') or 'event'),
                            tr.get('expert_id'),
                            tr.get('stage'),
                            str(tr.get('status') or 'ok'),
                            _canonical_json(tr.get('detail') or {}),
                            tr.get('elapsed_ms'),
                            str(tr.get('created_at') or now),
                        ),
                    )

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute('SELECT * FROM v8_expert_runs WHERE run_id = ?', (run_id,)).fetchone()
            return self._row_to_dict(conn, row) if row else None

    def list_runs(self, limit: int = 50) -> list[dict[str, Any]]:
        lim = max(1, min(200, int(limit)))
        with self._connect() as conn:
            rows = conn.execute(
                'SELECT run_id, idempotency_key, status, execution_mode, risk_level, discipline, study_type, execution_count, replay_hits, created_at, updated_at, telemetry_json FROM v8_expert_runs ORDER BY created_at DESC LIMIT ?',
                (lim,),
            ).fetchall()
            out: list[dict[str, Any]] = []
            for r in rows:
                tel = _safe_loads(r['telemetry_json'], {})
                out.append({
                    'run_id': r['run_id'],
                    'idempotency_key': r['idempotency_key'],
                    'status': r['status'],
                    'execution_mode': r['execution_mode'],
                    'risk_level': r['risk_level'],
                    'discipline': r['discipline'],
                    'study_type': r['study_type'],
                    'execution_count': int(r['execution_count']),
                    'replay_hits': int(r['replay_hits']),
                    'actual_agents_invoked': tel.get('actual_agents_invoked', []),
                    'actual_tool_calls': tel.get('actual_tool_calls', 0),
                    'actual_tokens': tel.get('actual_tokens'),
                    'actual_cost_usd': tel.get('actual_cost_usd'),
                    'created_at': r['created_at'],
                    'updated_at': r['updated_at'],
                })
            return out

    def summarize_ledger(self) -> dict[str, Any]:
        with self._connect() as conn:
            rows = conn.execute('SELECT status, execution_mode, telemetry_json FROM v8_expert_runs').fetchall()
            status_counts: Counter[str] = Counter()
            mode_counts: Counter[str] = Counter()
            total_tool_calls = 0
            total_model_calls = 0
            recent_failures: list[dict[str, Any]] = []
            for r in rows:
                status_counts[str(r['status'])] += 1
                mode_counts[str(r['execution_mode'])] += 1
                tel = _safe_loads(r['telemetry_json'], {})
                total_tool_calls += int(tel.get('actual_tool_calls') or 0)
                total_model_calls += int(tel.get('actual_model_calls') or 0)
                for fr in _as_list(tel.get('failure_reasons'))[-3:]:
                    if isinstance(fr, dict):
                        recent_failures.append(fr)
            return {
                'total_runs': len(rows),
                'by_status': dict(status_counts),
                'by_execution_mode': dict(mode_counts),
                'total_tool_calls': total_tool_calls,
                'total_model_calls': total_model_calls,
                'total_tokens_reported': None if total_model_calls == 0 else 0,
                'total_cost_usd': None,
                'recent_failures': recent_failures[-10:],
            }

    def _row_to_dict(self, conn: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
        trace_rows = conn.execute(
            'SELECT seq, event_type, expert_id, stage, status, detail_json, elapsed_ms, created_at FROM v8_expert_traces WHERE run_id = ? ORDER BY seq ASC',
            (row['run_id'],),
        ).fetchall()
        traces = [
            {
                'seq': int(t['seq']),
                'event_type': t['event_type'],
                'expert_id': t['expert_id'],
                'stage': t['stage'],
                'status': t['status'],
                'detail': _safe_loads(t['detail_json'], {}),
                'elapsed_ms': t['elapsed_ms'],
                'created_at': t['created_at'],
            }
            for t in trace_rows
        ]
        return {
            'run_id': row['run_id'],
            'idempotency_key': row['idempotency_key'],
            'input_hash': row['input_hash'],
            'status': row['status'],
            'execution_mode': row['execution_mode'],
            'risk_level': row['risk_level'],
            'discipline': row['discipline'],
            'study_type': row['study_type'],
            'budget': _safe_loads(row['budget_json'], {}),
            'routing': _safe_loads(row['routing_json'], {}),
            'checkpoint': _safe_loads(row['checkpoint_json'], {}),
            'result': _safe_loads(row['result_json'], {}),
            'telemetry': _safe_loads(row['telemetry_json'], {}),
            'execution_count': int(row['execution_count']),
            'replay_hits': int(row['replay_hits']),
            'traces': traces,
            'created_at': row['created_at'],
            'updated_at': row['updated_at'],
        }


# ---------------------------------------------------------------------------
# Expert Collaboration Orchestrator (DAG, Parallel, Escalation, Retry, WAL Pause/Resume, Idempotency)
# ---------------------------------------------------------------------------

class ExpertCollaborationOrchestrator:
    """Dynamic multi-expert orchestration engine with SQLite WAL checkpoints & honest telemetry."""

    def __init__(self, db_path: Path | str | None = None):
        self.store = ExpertRunStore(db_path=db_path)
        self.router = DynamicExpertRouter()

    def execute(
        self,
        *,
        research_question: str = '',
        issue: str = '',
        document: dict[str, Any] | None = None,
        discipline: str = 'general',
        study_type: str = 'unspecified',
        existing_evidence: Any = None,
        risk_level: str = 'medium',
        budget: dict[str, Any] | None = None,
        prior_expert_results: list[dict[str, Any]] | None = None,
        idempotency_key: str | None = None,
        allow_live_model: bool = False,
        allow_early_stop: bool = True,
        pause_after_wave: int | None = None,
        pause_before_expert: str | None = None,
        inject_step_failure: dict[str, Any] | None = None,
        simulate_model_failure: dict[str, Any] | bool | None = None,
    ) -> dict[str, Any]:
        """Route and execute dynamic expert collaboration with full WAL persistence."""
        idem_key = str(idempotency_key).strip() if isinstance(idempotency_key, str) and idempotency_key.strip() else None

        fingerprint_payload = {
            'research_question': research_question,
            'issue': issue,
            'document_hash': _sha256_obj(document) if document else 'none',
            'discipline': discipline,
            'study_type': study_type,
            'existing_evidence_hash': _sha256_obj(existing_evidence) if existing_evidence else 'none',
            'risk_level': risk_level,
            'budget': _normalize_budget_v2(budget),
            'prior_count': len(_as_list(prior_expert_results)),
            'allow_live_model': bool(allow_live_model),
        }
        input_hash = _sha256_obj(fingerprint_payload)

        # 1. Strict idempotency check BEFORE executing any expert or tool!
        if idem_key is not None:
            existing = self.store.get_by_idempotency_key(idem_key)
            if existing is not None:
                if existing['input_hash'] != input_hash:
                    raise ValueError(
                        f'idempotency_key="{idem_key}" 已被不同请求参数占用，拒绝重复执行。'
                    )
                replay_hits = self.store.record_idempotent_replay(existing['run_id'])
                persisted = copy.deepcopy(existing['result'])
                persisted['idempotent_replay'] = True
                persisted['duplicate_executions'] = 0
                persisted['execution_count'] = existing['execution_count']
                persisted['replay_hits'] = replay_hits
                return persisted

        t_start = time.perf_counter()
        run_id = f'expv8_{uuid4().hex[:16]}'
        budget_norm = _normalize_budget_v2(budget)

        # 2. Route dynamically
        routing = self.router.route(
            research_question=research_question,
            issue=issue,
            document=document,
            discipline=discipline,
            study_type=study_type,
            existing_evidence=existing_evidence,
            risk_level=risk_level,
            budget=budget_norm,
            prior_expert_results=prior_expert_results,
        )

        traces: list[dict[str, Any]] = []

        def _trace(event_type: str, status: str, *, expert_id: str | None = None, stage: str | None = None, detail: dict[str, Any] | None = None, elapsed_ms: float | None = None) -> None:
            traces.append({
                'seq': len(traces) + 1,
                'event_type': event_type,
                'expert_id': expert_id,
                'stage': stage,
                'status': status,
                'detail': detail or {},
                'elapsed_ms': round(elapsed_ms, 2) if elapsed_ms is not None else None,
                'created_at': _utc_now(),
            })

        _trace(
            'routing_completed',
            'ok',
            detail={
                'selected_experts': routing['selected_experts'],
                'unselected_count': len(routing['unselected_experts']),
                'execution_mode': routing['execution_plan']['execution_mode'],
                'counter_review_triggered': routing['counter_review_triggered'],
            },
        )

        # Validate any caller-supplied prior_expert_results through the strict 13-field & verbatim contract!
        sanitized_priors: list[dict[str, Any]] = []
        prior_validations: list[dict[str, Any]] = []
        for raw_p in _as_list(prior_expert_results):
            if not isinstance(raw_p, dict):
                continue
            p_copy = copy.deepcopy(raw_p)
            p_copy.setdefault('task_id', run_id)
            p_val = validate_expert_output_v2(p_copy, document, extra_sources=existing_evidence)
            prior_validations.append({
                'expert_id': p_copy.get('expert_id'),
                'valid': p_val['valid'],
                'verbatim_verification_failed': p_val['verbatim_verification_failed'],
                'quarantined_quotes_count': len(p_val['quarantined_quotes']),
            })
            if isinstance(p_val.get('sanitized_output'), dict):
                sanitized_priors.append(p_val['sanitized_output'])

        state: dict[str, Any] = {
            'run_id': run_id,
            'idempotency_key': idem_key,
            'input_hash': input_hash,
            'research_question': research_question,
            'issue': issue,
            'discipline': discipline,
            'study_type': study_type,
            'risk_level': routing['risk_level'],
            'budget': budget_norm,
            'routing': routing,
            'steps': copy.deepcopy(routing['execution_plan']['steps']),
            'completed_step_ids': [],
            'expert_outputs': {},
            'sanitized_priors': sanitized_priors,
            'prior_validations': prior_validations,
            'counter_review': None,
            'dynamic_escalations': [],
            'degraded_experts': [],
            'early_stopped_experts': [],
            'failure_reasons': [],
            'retry_count': 0,
            'actual_tool_calls': 0,
            'actual_model_calls': 0,
            'actual_agents_invoked': [],
            'parallel_waves_executed': [],
            'budget_exhausted': False,
            'execution_mode_telemetry': 'offline_deterministic',
            'actual_model_used': None,
            'actual_tokens': None,
            'actual_cost_usd': None,
            'allow_live_model': bool(allow_live_model),
            'allow_early_stop': bool(allow_early_stop),
            'traces': traces,
            'reused_completed_steps': [],
        }

        return self._run_loop(
            state=state,
            document=document,
            existing_evidence=existing_evidence,
            t_start=t_start,
            pause_after_wave=pause_after_wave,
            pause_before_expert=pause_before_expert,
            inject_step_failure=inject_step_failure,
            simulate_model_failure=simulate_model_failure,
        )

    def pause_run(self, run_id: str, *, reason: str = 'manual_pause') -> dict[str, Any]:
        """Transition a persisted run to paused state in SQLite WAL."""
        record = self.store.get_run(run_id)
        if record is None:
            raise KeyError(f'找不到专家协同运行记录：{run_id}')
        if record['status'] in ('completed', 'failed'):
            return record['result']

        checkpoint = record['checkpoint']
        checkpoint['paused_reason'] = reason
        checkpoint['paused_at'] = _utc_now()
        traces = list(record['traces'])
        traces.append({
            'seq': len(traces) + 1,
            'event_type': 'run_paused',
            'expert_id': None,
            'stage': None,
            'status': 'paused',
            'detail': {'reason': reason},
            'elapsed_ms': None,
            'created_at': _utc_now(),
        })
        result = copy.deepcopy(record['result'])
        result['status'] = 'paused'
        result['paused_reason'] = reason
        telemetry = copy.deepcopy(record['telemetry'])
        telemetry['status'] = 'paused'

        self.store.save_run(
            run_id=run_id,
            idempotency_key=record['idempotency_key'],
            input_hash=record['input_hash'],
            status='paused',
            execution_mode=record['execution_mode'],
            risk_level=record['risk_level'],
            discipline=record['discipline'],
            study_type=record['study_type'],
            budget=record['budget'],
            routing=record['routing'],
            checkpoint=checkpoint,
            result=result,
            telemetry=telemetry,
            traces=traces,
        )
        return result

    def resume_run(
        self,
        run_id: str,
        *,
        document: dict[str, Any] | None = None,
        existing_evidence: Any = None,
        inject_step_failure: dict[str, Any] | None = None,
        simulate_model_failure: dict[str, Any] | bool | None = None,
    ) -> dict[str, Any]:
        """Resume a paused run from its SQLite WAL checkpoint with zero duplicate recomputation."""
        record = self.store.get_run(run_id)
        if record is None:
            raise KeyError(f'找不到专家协同运行记录：{run_id}')
        if record['status'] == 'completed':
            res = copy.deepcopy(record['result'])
            res['resumed_from_wal'] = False
            return res
        if record['status'] != 'paused':
            raise ValueError(f'仅支持恢复 paused 状态的运行记录，当前状态：{record["status"]}')

        t_start = time.perf_counter()
        state = copy.deepcopy(record['checkpoint'])
        state['traces'] = list(record['traces'])
        state['reused_completed_steps'] = list(state.get('completed_step_ids', []))
        state['traces'].append({
            'seq': len(state['traces']) + 1,
            'event_type': 'run_resumed',
            'expert_id': None,
            'stage': None,
            'status': 'running',
            'detail': {'reused_completed_steps': state['reused_completed_steps']},
            'elapsed_ms': None,
            'created_at': _utc_now(),
        })

        # Fallback to checkpointed lightweight document/evidence if caller didn't re-supply them
        eff_doc = document if document is not None else state.get('_saved_document')
        eff_ev = existing_evidence if existing_evidence is not None else state.get('_saved_existing_evidence')

        result = self._run_loop(
            state=state,
            document=eff_doc,
            existing_evidence=eff_ev,
            t_start=t_start,
            pause_after_wave=None,
            pause_before_expert=None,
            inject_step_failure=inject_step_failure,
            simulate_model_failure=simulate_model_failure,
        )
        result['resumed_from_wal'] = True
        result['reused_completed_steps'] = list(state['reused_completed_steps'])
        return result

    def _run_loop(
        self,
        *,
        state: dict[str, Any],
        document: dict[str, Any] | None,
        existing_evidence: Any,
        t_start: float,
        pause_after_wave: int | None,
        pause_before_expert: str | None,
        inject_step_failure: dict[str, Any] | None,
        simulate_model_failure: dict[str, Any] | bool | None,
    ) -> dict[str, Any]:
        traces = state['traces']
        budget = state['budget']
        run_id = state['run_id']
        routing = state['routing']

        def _trace(event_type: str, status: str, *, expert_id: str | None = None, stage: str | None = None, detail: dict[str, Any] | None = None, elapsed_ms: float | None = None) -> None:
            traces.append({
                'seq': len(traces) + 1,
                'event_type': event_type,
                'expert_id': expert_id,
                'stage': stage,
                'status': status,
                'detail': detail or {},
                'elapsed_ms': round(elapsed_ms, 2) if elapsed_ms is not None else None,
                'created_at': _utc_now(),
            })

        # Handle controlled model-failure fault injection (explicitly marked as test trigger, never fake output)
        model_failure_degraded = False
        if simulate_model_failure:
            fail_info = simulate_model_failure if isinstance(simulate_model_failure, dict) else {
                'error_code': 'insufficient_balance',
                'http_status': 402,
                'message': '模型账户余额不足（HTTP 402，故障注入测试触发），已诚实降级为离线确定性核查，未伪造模型输出。',
            }
            failure_entry = {
                'step_id': 'model_backend_probe',
                'expert_id': None,
                'attempt': 1,
                'error_code': str(fail_info.get('error_code') or fail_info.get('code') or 'model_call_failed'),
                'http_status': fail_info.get('http_status'),
                'message': str(fail_info.get('message') or '模型调用失败，已降级为离线确定性执行。'),
                'fault_injected': True,
            }
            state['failure_reasons'].append(failure_entry)
            model_failure_degraded = True
            _trace('model_call_failed_degraded', 'degraded', detail=failure_entry)

        # Track failure injection attempts per expert_id
        inj_cfg = inject_step_failure if isinstance(inject_step_failure, dict) else None
        inj_expert = str(inj_cfg.get('expert_id') or '').strip() if inj_cfg else ''
        inj_fail_times = int(inj_cfg.get('fail_times', 1)) if inj_cfg else 0
        inj_attempts_map: dict[str, int] = {}

        escalation_signals_all: list[dict[str, Any]] = []
        escalation_performed = bool(state.get('dynamic_escalations'))
        waves_executed_this_call = 0
        paused_now = False
        paused_reason = ''

        while True:
            dag = _validate_dag_via_registry(state['steps'])
            if not dag.get('valid'):
                raise RuntimeError(f"运行期 DAG 校验失败：{dag.get('errors')}")

            step_by_id = {s['step_id']: s for s in state['steps']}
            completed_set = set(state['completed_step_ids'])
            degraded_set = {d['step_id'] for d in state['degraded_experts']}
            early_set = {e['step_id'] for e in state['early_stopped_experts']}
            done_or_skipped = completed_set | degraded_set | early_set

            # Find all currently ready pending steps (all depends_on in done_or_skipped)
            ready_steps = [
                step_by_id[sid]
                for sid in dag['topological_order']
                if sid not in done_or_skipped and all(dep in done_or_skipped for dep in step_by_id[sid].get('depends_on', []))
            ]

            if not ready_steps:
                # Check conditional dynamic escalation before exiting loop!
                if not escalation_performed and escalation_signals_all and not state['budget_exhausted']:
                    planned_experts = {s['expert_id'] for s in state['steps']}
                    new_experts: list[str] = []
                    if 'domain_specialist_expert' not in planned_experts and len(state['actual_agents_invoked']) < budget['max_experts']:
                        new_experts.append('domain_specialist_expert')
                    if 'independent_counter_reviewer' not in planned_experts and (len(state['actual_agents_invoked']) + len(new_experts)) < budget['max_experts']:
                        new_experts.append('independent_counter_reviewer')
                    # If budget only has 1 slot left, prioritize independent_counter_reviewer!
                    if 'independent_counter_reviewer' not in planned_experts and 'independent_counter_reviewer' not in new_experts and len(state['actual_agents_invoked']) < budget['max_experts']:
                        new_experts = ['independent_counter_reviewer']

                    if new_experts:
                        escalation_performed = True
                        prev_done = list(state['completed_step_ids'])
                        added_step_ids: list[str] = []
                        for ne in new_experts:
                            sid = f'step_{len(state["steps"]) + 1:02d}_{ne}'
                            deps = list(prev_done) if ne != 'independent_counter_reviewer' else (list(added_step_ids) or list(prev_done))
                            state['steps'].append({
                                'step_id': sid,
                                'expert_id': ne,
                                'role_name_zh': EXPERT_ROLES_V2[ne].role_name_zh,
                                'stage_role': 'conditional_escalation',
                                'depends_on': deps,
                                'parallel_safe': False,
                            })
                            added_step_ids.append(sid)
                            if ne not in routing['selected_experts']:
                                routing['selected_experts'].append(ne)
                            routing['unselected_experts'] = [
                                u for u in routing['unselected_experts'] if u['expert_id'] != ne
                            ]
                            routing['routing_reasons'][ne] = f"条件动态升级触发：{escalation_signals_all[0].get('detail')}"
                        routing['execution_plan']['execution_mode'] = 'conditional_escalation'
                        routing['execution_plan']['steps'] = copy.deepcopy(state['steps'])
                        routing['execution_plan']['dag_validation'] = _validate_dag_via_registry(state['steps'])
                        if 'independent_counter_reviewer' in new_experts:
                            routing['counter_review_triggered'] = True
                            routing['counter_review_trigger_reasons'].append(
                                f"运行中动态升级：{escalation_signals_all[0].get('detail')}"
                            )
                        esc_record = {
                            'trigger_signals': escalation_signals_all[:4],
                            'appended_experts': new_experts,
                            'appended_step_ids': added_step_ids,
                            'revalidated_dag_valid': bool(routing['execution_plan']['dag_validation']['valid']),
                        }
                        state['dynamic_escalations'].append(esc_record)
                        _trace('conditional_escalation', 'escalated', detail=esc_record)
                        continue
                    elif 'independent_counter_reviewer' not in planned_experts:
                        # Budget blocked escalation — record honestly!
                        state['budget_exhausted'] = True
                        state['degraded_experts'].append({
                            'step_id': 'escalation_independent_counter_reviewer',
                            'expert_id': 'independent_counter_reviewer',
                            'role_name_zh': EXPERT_ROLES_V2['independent_counter_reviewer'].role_name_zh,
                            'status': 'skipped_budget_exhausted',
                            'reason': f"高风险信号触发条件升级，但受 budget.max_experts={budget['max_experts']} 限制未能追加，已降级并标记需人工复核",
                        })
                        escalation_performed = True
                break

            # Pause before specified expert (checkpoint pause)
            if pause_before_expert and any(s['expert_id'] == pause_before_expert for s in ready_steps):
                paused_now = True
                paused_reason = f'pause_before_expert:{pause_before_expert}'
                break

            # Group ready steps into a parallel wave (respecting parallel_safe)
            parallel_wave: list[dict[str, Any]] = []
            for st in ready_steps:
                if not parallel_wave:
                    parallel_wave.append(st)
                    if not st.get('parallel_safe', True):
                        break
                elif st.get('parallel_safe', True):
                    parallel_wave.append(st)

            # Pre-wave budget check & graceful degradation
            executable_wave: list[dict[str, Any]] = []
            for st in parallel_wave:
                elapsed_s = time.perf_counter() - t_start
                budget_breach: str | None = None
                if len(state['actual_agents_invoked']) + len(executable_wave) >= budget['max_experts']:
                    budget_breach = f"已达最大专家预算上限 max_experts={budget['max_experts']}"
                elif state['actual_tool_calls'] >= budget['max_tool_calls']:
                    budget_breach = f"已达最大工具调用预算上限 max_tool_calls={budget['max_tool_calls']}"
                elif elapsed_s >= budget['max_wall_s']:
                    budget_breach = f"已达最大墙钟时间预算上限 max_wall_s={budget['max_wall_s']}s"

                if budget_breach:
                    state['budget_exhausted'] = True
                    deg = {
                        'step_id': st['step_id'],
                        'expert_id': st['expert_id'],
                        'role_name_zh': st['role_name_zh'],
                        'status': 'skipped_budget_exhausted',
                        'reason': budget_breach,
                    }
                    state['degraded_experts'].append(deg)
                    _trace('budget_exhausted_skip', 'degraded', expert_id=st['expert_id'], stage=st.get('stage_role'), detail=deg)
                else:
                    executable_wave.append(st)

            if not executable_wave:
                continue

            # Early dynamic stop check if all previous experts found completely empty material
            if (
                state['allow_early_stop']
                and state['completed_step_ids']
                and not _extract_paragraphs(document)
                and not _extract_papers(document, existing_evidence)
                and not state['sanitized_priors']
                and all(_classify_opinion_stance(o) == 'insufficient' for o in state['expert_outputs'].values())
            ):
                for st in executable_wave:
                    if st['expert_id'] != 'independent_counter_reviewer':
                        es = {
                            'step_id': st['step_id'],
                            'expert_id': st['expert_id'],
                            'role_name_zh': st['role_name_zh'],
                            'status': 'early_stopped',
                            'reason': '上游核查已确认材料严重不足且无附加跨论文证据，动态早停以避免无效计算',
                        }
                        state['early_stopped_experts'].append(es)
                        _trace('early_dynamic_stop', 'early_stopped', expert_id=st['expert_id'], detail=es)
                executable_wave = [st for st in executable_wave if st['expert_id'] == 'independent_counter_reviewer']
                if not executable_wave:
                    continue

            # Execute wave (parallel ThreadPoolExecutor when >1 expert, direct when 1)
            upstream_snapshot = list(state['sanitized_priors']) + [
                state['expert_outputs'][sid] for sid in state['completed_step_ids'] if sid in state['expert_outputs']
            ]

            def _exec_one(st: dict[str, Any]) -> dict[str, Any]:
                eid = st['expert_id']
                sid = st['step_id']
                max_attempts = 1 + int(budget['max_retries'])
                step_failures: list[dict[str, Any]] = []
                step_retries = 0
                st_t0 = time.perf_counter()

                for attempt in range(1, max_attempts + 1):
                    try:
                        # Controlled fault injection for retry & failure degradation tests
                        if inj_cfg and eid == inj_expert:
                            seen = inj_attempts_map.get(eid, 0) + 1
                            inj_attempts_map[eid] = seen
                            if seen <= inj_fail_times:
                                raise RuntimeError(
                                    str(inj_cfg.get('message') or f'故障注入：专家 {eid} 第 {seen} 次执行临时失败')
                                )
                        cr_holder: list[dict[str, Any]] = []
                        out, tcalls, esc_sigs = _run_single_expert_deterministic(
                            eid,
                            task_id=run_id,
                            research_question=state['research_question'] or state['issue'],
                            document=document,
                            discipline=state['discipline'],
                            study_type=state['study_type'],
                            existing_evidence=existing_evidence,
                            risk_level=state['risk_level'],
                            upstream_outputs=upstream_snapshot,
                            counter_review_holder=cr_holder,
                            cache_db_path=self.store.db_path.parent / 'open_research_cache.sqlite3',
                        )
                        return {
                            'ok': True,
                            'step': st,
                            'output': out,
                            'tool_calls': tcalls,
                            'escalation_signals': esc_sigs,
                            'counter_review': cr_holder[0] if cr_holder else None,
                            'failures': step_failures,
                            'retries': step_retries,
                            'elapsed_ms': (time.perf_counter() - st_t0) * 1000.0,
                        }
                    except Exception as exc:
                        err_code = str(inj_cfg.get('error_code') or 'step_execution_error') if (inj_cfg and eid == inj_expert) else 'step_execution_error'
                        step_failures.append({
                            'step_id': sid,
                            'expert_id': eid,
                            'attempt': attempt,
                            'error_code': err_code,
                            'message': str(exc),
                            'fault_injected': bool(inj_cfg and eid == inj_expert),
                        })
                        if attempt < max_attempts:
                            step_retries += 1
                            continue
                        return {
                            'ok': False,
                            'step': st,
                            'output': None,
                            'tool_calls': 0,
                            'escalation_signals': [],
                            'counter_review': None,
                            'failures': step_failures,
                            'retries': step_retries,
                            'elapsed_ms': (time.perf_counter() - st_t0) * 1000.0,
                        }
                raise AssertionError('unreachable')

            wave_results: list[dict[str, Any]] = []
            if len(executable_wave) > 1:
                with ThreadPoolExecutor(max_workers=min(4, len(executable_wave))) as pool:
                    futures = [pool.submit(_exec_one, st) for st in executable_wave]
                    wave_results = [f.result() for f in futures]
            else:
                wave_results = [_exec_one(executable_wave[0])]

            state['parallel_waves_executed'].append({
                'wave_index': len(state['parallel_waves_executed']) + 1,
                'parallel': len(executable_wave) > 1,
                'experts': [st['expert_id'] for st in executable_wave],
            })

            for wr in wave_results:
                st = wr['step']
                eid = st['expert_id']
                sid = st['step_id']
                state['retry_count'] += wr['retries']
                state['failure_reasons'].extend(wr['failures'])
                for fl in wr['failures']:
                    _trace('step_attempt_failed', 'retrying' if wr['ok'] else 'failed', expert_id=eid, stage=st.get('stage_role'), detail=fl)

                if wr['ok']:
                    state['completed_step_ids'].append(sid)
                    state['expert_outputs'][sid] = wr['output']
                    state['actual_tool_calls'] += wr['tool_calls']
                    if eid not in state['actual_agents_invoked']:
                        state['actual_agents_invoked'].append(eid)
                    escalation_signals_all.extend(wr['escalation_signals'])
                    if wr['counter_review'] is not None:
                        state['counter_review'] = wr['counter_review']
                    _trace(
                        'expert_completed',
                        'ok',
                        expert_id=eid,
                        stage=st.get('stage_role'),
                        detail={
                            'tool_calls': wr['tool_calls'],
                            'confidence': wr['output'].get('confidence'),
                            'requires_human_review': wr['output'].get('requires_human_review'),
                            'escalation_signals_count': len(wr['escalation_signals']),
                        },
                        elapsed_ms=wr['elapsed_ms'],
                    )
                else:
                    deg = {
                        'step_id': sid,
                        'expert_id': eid,
                        'role_name_zh': st['role_name_zh'],
                        'status': 'failed_degraded',
                        'reason': wr['failures'][-1]['message'] if wr['failures'] else '专家执行失败并优雅降级',
                    }
                    state['degraded_experts'].append(deg)
                    _trace('expert_failed_degraded', 'degraded', expert_id=eid, stage=st.get('stage_role'), detail=deg, elapsed_ms=wr['elapsed_ms'])

            waves_executed_this_call += 1
            if pause_after_wave is not None and waves_executed_this_call >= pause_after_wave:
                # Only pause if there are remaining unexecuted steps
                rem = [
                    s['step_id'] for s in state['steps']
                    if s['step_id'] not in (set(state['completed_step_ids']) | {d['step_id'] for d in state['degraded_experts']} | {e['step_id'] for e in state['early_stopped_experts']})
                ]
                if rem:
                    paused_now = True
                    paused_reason = f'pause_after_wave:{pause_after_wave}'
                    break

        # Gather all outputs (prior + freshly executed)
        ordered_outputs = [state['expert_outputs'][sid] for sid in state['completed_step_ids'] if sid in state['expert_outputs']]
        all_opinions_for_adjudication = list(state['sanitized_priors']) + ordered_outputs
        papers = _extract_papers(document, existing_evidence)

        # Independence audit + non-majority-vote adjudication
        if state['counter_review'] is not None:
            independence_audit = state['counter_review']['independence_audit']
            adjudication = state['counter_review']['adjudication']
        else:
            independence_audit = audit_expert_independence_v2(all_opinions_for_adjudication, papers=papers)
            adjudication = adjudicate_expert_conflicts_v2(
                all_opinions_for_adjudication,
                independence_audit=independence_audit,
                document=document,
                papers=papers,
            )

        # Build complete unexecuted_experts list across all 7 experts
        executed_set = set(state['actual_agents_invoked'])
        degraded_by_eid = {d['expert_id']: d for d in state['degraded_experts']}
        early_by_eid = {e['expert_id']: e for e in state['early_stopped_experts']}
        unselected_by_eid = {u['expert_id']: u for u in routing['unselected_experts']}

        unexecuted_experts: list[dict[str, Any]] = []
        for eid in EXPERT_IDS_V2:
            if eid in executed_set:
                continue
            if eid in degraded_by_eid:
                unexecuted_experts.append({
                    'expert_id': eid,
                    'role_name_zh': EXPERT_ROLES_V2[eid].role_name_zh,
                    'status': degraded_by_eid[eid]['status'],
                    'reason': degraded_by_eid[eid]['reason'],
                })
            elif eid in early_by_eid:
                unexecuted_experts.append({
                    'expert_id': eid,
                    'role_name_zh': EXPERT_ROLES_V2[eid].role_name_zh,
                    'status': 'early_stopped',
                    'reason': early_by_eid[eid]['reason'],
                })
            elif paused_now and any(s['expert_id'] == eid for s in state['steps']):
                unexecuted_experts.append({
                    'expert_id': eid,
                    'role_name_zh': EXPERT_ROLES_V2[eid].role_name_zh,
                    'status': 'pending_paused',
                    'reason': f'运行已在检查点暂停（{paused_reason}），待 WAL 恢复后执行',
                })
            elif eid in unselected_by_eid:
                unexecuted_experts.append(unselected_by_eid[eid])
            else:
                unexecuted_experts.append({
                    'expert_id': eid,
                    'role_name_zh': EXPERT_ROLES_V2[eid].role_name_zh,
                    'status': 'not_executed',
                    'reason': '未纳入本轮执行',
                })

        # Determine final run status honestly
        has_degradation = bool(state['budget_exhausted'] or state['degraded_experts'] or model_failure_degraded)
        if paused_now:
            run_status = 'paused'
            _trace('run_paused_checkpoint', 'paused', detail={'reason': paused_reason, 'completed_steps': len(state['completed_step_ids'])})
        elif has_degradation:
            run_status = 'completed_degraded'
            _trace('run_completed_degraded', 'completed_degraded', detail={'budget_exhausted': state['budget_exhausted'], 'degraded_count': len(state['degraded_experts'])})
        else:
            run_status = 'completed'
            _trace('run_completed', 'completed', detail={'executed_experts': state['actual_agents_invoked']})

        elapsed_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
        evidence_sources_flat = sorted({
            str(s.get('source_id') or s.get('paper_id') or s.get('dataset_id') or s.get('id') or '')
            for o in all_opinions_for_adjudication
            for s in _as_list(o.get('source_evidence'))
            if isinstance(s, dict) and str(s.get('source_id') or s.get('paper_id') or s.get('dataset_id') or s.get('id') or '').strip()
        })

        telemetry = {
            'actual_agents_invoked': list(state['actual_agents_invoked']),
            'unexecuted_experts': unexecuted_experts,
            'execution_mode': state['execution_mode_telemetry'],
            'actual_model_used': state['actual_model_used'],
            'actual_tool_calls': int(state['actual_tool_calls']),
            'actual_model_calls': int(state['actual_model_calls']),
            'actual_elapsed_ms': elapsed_ms,
            'actual_tokens': state['actual_tokens'],
            'actual_cost_usd': state['actual_cost_usd'],
            'retry_count': int(state['retry_count']),
            'failure_reasons': list(state['failure_reasons']),
            'evidence_sources': evidence_sources_flat,
            'status': run_status,
            'budget_limits': budget,
            'budget_exhausted': bool(state['budget_exhausted']),
            'degraded': has_degradation,
            'parallel_waves_executed': list(state['parallel_waves_executed']),
            'estimated_vs_actual': {
                'estimated': routing['estimated_resources'],
                'actual': {
                    'is_estimate': False,
                    'experts_invoked': len(state['actual_agents_invoked']),
                    'tool_calls': int(state['actual_tool_calls']),
                    'model_calls': int(state['actual_model_calls']),
                    'elapsed_ms': elapsed_ms,
                    'tokens': state['actual_tokens'],
                    'cost_usd': state['actual_cost_usd'],
                },
            },
        }

        result: dict[str, Any] = {
            'schema': SCHEMA_EXPERT_COLLAB_V2,
            'run_id': run_id,
            'idempotency_key': state['idempotency_key'],
            'idempotent_replay': False,
            'duplicate_executions': 0,
            'execution_count': 1,
            'replay_hits': 0,
            'status': run_status,
            'paused_reason': paused_reason or None,
            'resumed_from_wal': False,
            'reused_completed_steps': list(state.get('reused_completed_steps', [])),
            'routing': routing,
            'expert_outputs': ordered_outputs,
            'prior_expert_outputs_validated': list(state['sanitized_priors']),
            'prior_validations': list(state['prior_validations']),
            'dynamic_escalations': list(state['dynamic_escalations']),
            'degraded_experts': list(state['degraded_experts']),
            'early_stopped_experts': list(state['early_stopped_experts']),
            'counter_review': state['counter_review'],
            'independence_audit': independence_audit,
            'independence_verified': bool(independence_audit['independence_verified']),
            'independence_status': independence_audit['independence_status'],
            'independence_label_zh': independence_audit['independence_label_zh'],
            'adjudication': adjudication,
            'telemetry': telemetry,
            'traces': list(traces),
            'requires_human_review': bool(
                adjudication['requires_human_review']
                or routing['requires_human_review']
                or has_degradation
                or paused_now
            ),
            'auto_ticket_closure': False,
            'epistemic_notice': EXPERT_COLLAB_EPISTEMIC_NOTICE,
        }

        # Persist WAL checkpoint (store small doc/evidence when paused so resume_run works even without re-passing)
        checkpoint_to_save = copy.deepcopy(state)
        checkpoint_to_save.pop('traces', None)
        if paused_now:
            checkpoint_to_save['_saved_document'] = document
            checkpoint_to_save['_saved_existing_evidence'] = existing_evidence
        else:
            checkpoint_to_save.pop('_saved_document', None)
            checkpoint_to_save.pop('_saved_existing_evidence', None)

        self.store.save_run(
            run_id=run_id,
            idempotency_key=state['idempotency_key'],
            input_hash=state['input_hash'],
            status=run_status,
            execution_mode=state['execution_mode_telemetry'],
            risk_level=state['risk_level'],
            discipline=state['discipline'],
            study_type=state['study_type'],
            budget=budget,
            routing=routing,
            checkpoint=checkpoint_to_save,
            result=result,
            telemetry=telemetry,
            traces=traces,
        )
        return result


def execute_expert_collaboration_v2(
    *,
    research_question: str = '',
    issue: str = '',
    document: dict[str, Any] | None = None,
    discipline: str = 'general',
    study_type: str = 'unspecified',
    existing_evidence: Any = None,
    risk_level: str = 'medium',
    budget: dict[str, Any] | None = None,
    prior_expert_results: list[dict[str, Any]] | None = None,
    idempotency_key: str | None = None,
    db_path: Path | str | None = None,
    allow_live_model: bool = False,
    allow_early_stop: bool = True,
    pause_after_wave: int | None = None,
    pause_before_expert: str | None = None,
    inject_step_failure: dict[str, Any] | None = None,
    simulate_model_failure: dict[str, Any] | bool | None = None,
) -> dict[str, Any]:
    """Public entry point for dynamic multi-expert collaboration execution."""
    return ExpertCollaborationOrchestrator(db_path=db_path).execute(
        research_question=research_question,
        issue=issue,
        document=document,
        discipline=discipline,
        study_type=study_type,
        existing_evidence=existing_evidence,
        risk_level=risk_level,
        budget=budget,
        prior_expert_results=prior_expert_results,
        idempotency_key=idempotency_key,
        allow_live_model=allow_live_model,
        allow_early_stop=allow_early_stop,
        pause_after_wave=pause_after_wave,
        pause_before_expert=pause_before_expert,
        inject_step_failure=inject_step_failure,
        simulate_model_failure=simulate_model_failure,
    )


def pause_expert_run_v2(run_id: str, *, reason: str = 'manual_pause', db_path: Path | str | None = None) -> dict[str, Any]:
    return ExpertCollaborationOrchestrator(db_path=db_path).pause_run(run_id, reason=reason)


def resume_expert_run_v2(
    run_id: str,
    *,
    document: dict[str, Any] | None = None,
    existing_evidence: Any = None,
    db_path: Path | str | None = None,
    inject_step_failure: dict[str, Any] | None = None,
    simulate_model_failure: dict[str, Any] | bool | None = None,
) -> dict[str, Any]:
    return ExpertCollaborationOrchestrator(db_path=db_path).resume_run(
        run_id,
        document=document,
        existing_evidence=existing_evidence,
        inject_step_failure=inject_step_failure,
        simulate_model_failure=simulate_model_failure,
    )


def get_expert_run_v2(run_id: str, *, db_path: Path | str | None = None) -> dict[str, Any] | None:
    return ExpertRunStore(db_path=db_path).get_run(run_id)


def list_expert_runs_v2(*, db_path: Path | str | None = None, limit: int = 50) -> list[dict[str, Any]]:
    return ExpertRunStore(db_path=db_path).list_runs(limit=limit)


# ---------------------------------------------------------------------------
# Honest Real Telemetry, Budget & Model Status
# ---------------------------------------------------------------------------

def get_expert_budget_and_model_status(
    *,
    db_path: Path | str | None = None,
    local_model_config_path: Path | None = None,
    probe_workswarm: bool = True,
) -> dict[str, Any]:
    """Honestly report model configuration, WorkSwarm runtime status & real WAL budget ledger.

    Never leaks API keys or secrets, never fabricates token usage or costs, and truthfully
    reports offline defaults or online model blockers (e.g. unconfigured key or HTTP 402).
    """
    from prototype.llm_bridge import ModelError, detailed_model_status

    try:
        model_info = detailed_model_status(local_path=local_model_config_path)
        model_config_ok = True
        model_error_detail = None
    except ModelError as exc:
        model_info = {
            'provider': None,
            'protocol': None,
            'base_url': None,
            'model': None,
            'configured': False,
            'environment_key': False,
            'key_mask': None,
            'sdk': 'openjiuwen.core.foundation.llm',
        }
        model_config_ok = False
        model_error_detail = {'code': exc.code, 'message': str(exc)}

    if probe_workswarm:
        from prototype.jiuwen_swarm import runtime_status as probe_swarm_status

        try:
            swarm_status = probe_swarm_status()
        except Exception as exc:
            swarm_status = {'available': False, 'reason': str(exc), 'model_calls': 0}
    else:
        swarm_status = {'available': False, 'reason': 'probe_workswarm=False（跳过子进程探测）', 'model_calls': 0}

    store = ExpertRunStore(db_path=db_path)
    ledger = store.summarize_ledger()

    # Determine honest live-model readiness / blocking reason
    recent_402 = any(
        f.get('http_status') == 402 or f.get('error_code') == 'insufficient_balance'
        for f in _as_list(ledger.get('recent_failures'))
    )
    if not model_config_ok:
        live_status = 'invalid_model_config'
        live_note = '模型公开配置无效，默认运行离线确定性模式。'
    elif not model_info.get('configured'):
        live_status = 'not_configured_offline_only'
        live_note = '未配置在线模型凭据，系统默认安全运行于 offline_deterministic 模式（0 模型调用，tokens=null）。'
    elif recent_402:
        live_status = 'blocked_insufficient_balance_http_402'
        live_note = '检测到在线模型余额不足（HTTP 402）记录，在线调用受外部账户余额阻塞；已自动保持离线确定性可用。'
    else:
        live_status = 'configured_offline_first'
        live_note = '本地模型配置已就绪，但本引擎默认 offline_deterministic（仅显式授权时发起在线调用，不伪造 Token/费用）。'

    return {
        'schema': 'lunheng.expert-budget-model-status.v8',
        'default_execution_mode': 'offline_deterministic',
        'default_budget': dict(DEFAULT_BUDGET_V2),
        'model_status': {
            'provider': model_info.get('provider'),
            'protocol': model_info.get('protocol'),
            'model': model_info.get('model'),
            'configured': bool(model_info.get('configured', False)),
            'environment_key': bool(model_info.get('environment_key', False)),
            'key_mask': model_info.get('key_mask'),
            'sdk': model_info.get('sdk', 'openjiuwen.core.foundation.llm'),
            'live_readiness': live_status,
            'live_note': live_note,
            'config_error': model_error_detail,
        },
        'workswarm_runtime': swarm_status,
        'budget_ledger': ledger,
        'db_path': str(store.db_path),
        'honesty_guarantees': {
            'offline_tokens_always_null': True,
            'offline_cost_always_null': True,
            'secrets_never_exposed': True,
            'offline_never_labelled_live_llm': True,
        },
    }


# ---------------------------------------------------------------------------
# Independent 16-Case Agent Collaboration Benchmark (ZERO Case-ID Hardcoding)
# ---------------------------------------------------------------------------

def load_expert_collab_v2_cases(cases_path: Path | str | None = None) -> dict[str, Any]:
    path = Path(cases_path) if cases_path is not None else DEFAULT_EXPERT_CASES_PATH
    data = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(data, dict) or not isinstance(data.get('cases'), list):
        raise ValueError(f'无效的专家协同基准文件：{path}')
    return data


def _evaluate_single_benchmark_case(
    case: dict[str, Any],
    *,
    db_path: Path,
) -> dict[str, Any]:
    """Evaluate one benchmark case purely from its structured input & expected assertions (ZERO case_id branching)."""
    t0 = time.perf_counter()
    inp = _as_dict(case.get('input'))
    exp = _as_dict(case.get('expected'))
    exec_opts = _as_dict(inp.get('execution_options'))

    common_kwargs: dict[str, Any] = {
        'research_question': str(inp.get('research_question') or ''),
        'issue': str(inp.get('issue') or ''),
        'document': inp.get('document'),
        'discipline': str(inp.get('discipline') or 'general'),
        'study_type': str(inp.get('study_type') or 'unspecified'),
        'existing_evidence': inp.get('existing_evidence'),
        'risk_level': str(inp.get('risk_level') or 'medium'),
        'budget': inp.get('budget'),
        'prior_expert_results': inp.get('prior_expert_results'),
        'idempotency_key': exec_opts.get('idempotency_key'),
        'db_path': db_path,
        'allow_early_stop': bool(exec_opts.get('allow_early_stop', True)),
        'pause_after_wave': exec_opts.get('pause_after_wave'),
        'pause_before_expert': exec_opts.get('pause_before_expert'),
        'inject_step_failure': exec_opts.get('inject_step_failure'),
        'simulate_model_failure': exec_opts.get('simulate_model_failure'),
    }

    res = execute_expert_collaboration_v2(**common_kwargs)

    # Generic WAL pause/resume flow driven strictly by case input flag (not case_id!)
    resumed_res: dict[str, Any] | None = None
    if exec_opts.get('test_pause_and_resume') and res['status'] == 'paused':
        resumed_res = resume_expert_run_v2(
            res['run_id'],
            document=inp.get('document'),
            existing_evidence=inp.get('existing_evidence'),
            db_path=db_path,
        )

    # Generic idempotency replay flow driven strictly by case input flag (not case_id!)
    replay_res: dict[str, Any] | None = None
    if exec_opts.get('test_idempotent_replay') and exec_opts.get('idempotency_key'):
        replay_res = execute_expert_collaboration_v2(**common_kwargs)

    final_res = resumed_res if resumed_res is not None else res
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    checks: dict[str, Any] = {}
    metric_hits: dict[str, tuple[int, int]] = {
        'routing_accuracy': (0, 0),
        'evidence_grounding_rate': (0, 0),
        'independence_detection_accuracy': (0, 0),
        'counter_review_coverage': (0, 0),
        'false_consensus_prevention_rate': (0, 0),
        'failure_recovery_rate': (0, 0),
        'audit_integrity_rate': (0, 0),
        'idempotency_rate': (0, 0),
    }

    def _rec(metric: str, passed: bool) -> None:
        h, tot = metric_hits[metric]
        metric_hits[metric] = (h + (1 if passed else 0), tot + 1)

    routing = final_res['routing']
    telemetry = final_res['telemetry']
    adj = final_res['adjudication']
    cr = final_res.get('counter_review')
    selected = list(routing.get('selected_experts', []))
    invoked = list(telemetry.get('actual_agents_invoked', []))

    # 1. Routing checks
    if any(k in exp for k in ('exact_selected_count', 'must_include_experts', 'must_exclude_experts', 'expected_execution_mode', 'expected_escalation')):
        r_ok = True
        r_notes: list[str] = []
        if 'exact_selected_count' in exp and len(selected) != int(exp['exact_selected_count']):
            r_ok = False
            r_notes.append(f"selected_count={len(selected)} != {exp['exact_selected_count']}")
        if 'max_selected_count' in exp and len(selected) > int(exp['max_selected_count']):
            r_ok = False
            r_notes.append(f"selected_count={len(selected)} > {exp['max_selected_count']}")
        for must_e in _as_list(exp.get('must_include_experts')):
            if must_e not in selected and must_e not in invoked:
                r_ok = False
                r_notes.append(f'missing_expert:{must_e}')
        for excl_e in _as_list(exp.get('must_exclude_experts')):
            if excl_e in selected or excl_e in invoked:
                r_ok = False
                r_notes.append(f'unexpected_expert:{excl_e}')
        if 'expected_execution_mode' in exp:
            actual_mode = routing['execution_plan']['execution_mode']
            if actual_mode != exp['expected_execution_mode']:
                r_ok = False
                r_notes.append(f"execution_mode={actual_mode} != {exp['expected_execution_mode']}")
        if exp.get('expected_escalation') is True and not final_res.get('dynamic_escalations'):
            r_ok = False
            r_notes.append('expected dynamic escalation did not trigger')
        # Verify unselected experts are explicitly marked not_executed (never silently dropped)
        all_accounted = set(invoked) | {u['expert_id'] for u in telemetry['unexecuted_experts']}
        if all_accounted != set(EXPERT_IDS_V2):
            r_ok = False
            r_notes.append('unexecuted_experts incomplete')
        checks['routing'] = {'passed': r_ok, 'selected': selected, 'invoked': invoked, 'execution_mode': routing['execution_plan']['execution_mode'], 'notes': r_notes}
        _rec('routing_accuracy', r_ok)

    # 2. Evidence grounding & verbatim quote rejection checks
    all_outputs = list(final_res.get('expert_outputs', []))
    grounding_ok = True
    grounding_notes: list[str] = []
    for out in all_outputs:
        for q in _as_list(out.get('direct_quotes')):
            if not isinstance(q, dict) or not q.get('verified'):
                grounding_ok = False
                grounding_notes.append(f"unverified quote leaked in {out.get('expert_id')}")
    if exp.get('expect_fabricated_quote_rejected'):
        prior_quarantined = sum(int(pv.get('quarantined_quotes_count', 0)) for pv in _as_list(final_res.get('prior_validations')))
        cr_rejected = int(_as_dict(_as_dict(cr).get('stage_3_evidence_cross_verification')).get('rejected_count') or 0)
        any_flag = any(bool(po.get('verbatim_verification_failed')) for po in _as_list(final_res.get('prior_expert_outputs_validated')))
        if not (prior_quarantined > 0 or cr_rejected > 0) or not any_flag:
            grounding_ok = False
            grounding_notes.append('fabricated quote was not quarantined with verbatim_verification_failed')
    checks['evidence_grounding'] = {'passed': grounding_ok, 'notes': grounding_notes}
    _rec('evidence_grounding_rate', grounding_ok)

    # 3. Independence detection checks
    if any(k in exp for k in ('expected_independence_verified', 'expected_independence_label_zh', 'max_effective_independent_sources')):
        ind_ok = True
        ind_notes: list[str] = []
        if 'expected_independence_verified' in exp and bool(final_res['independence_verified']) != bool(exp['expected_independence_verified']):
            ind_ok = False
            ind_notes.append(f"independence_verified={final_res['independence_verified']} != {exp['expected_independence_verified']}")
        if 'expected_independence_label_zh' in exp and final_res['independence_label_zh'] != exp['expected_independence_label_zh']:
            ind_ok = False
            ind_notes.append(f"label={final_res['independence_label_zh']} != {exp['expected_independence_label_zh']}")
        if 'max_effective_independent_sources' in exp:
            eff_max = int(final_res['independence_audit'].get('effective_independent_sources_max', 0))
            if eff_max > int(exp['max_effective_independent_sources']):
                ind_ok = False
                ind_notes.append(f"effective_max={eff_max} > {exp['max_effective_independent_sources']}")
        checks['independence'] = {
            'passed': ind_ok,
            'independence_verified': final_res['independence_verified'],
            'independence_label_zh': final_res['independence_label_zh'],
            'notes': ind_notes,
        }
        _rec('independence_detection_accuracy', ind_ok)

    # 4. Counter-review 5-stage coverage checks
    if exp.get('expect_counter_review_5_stages'):
        cr_ok = (
            isinstance(cr, dict)
            and tuple(cr.get('stages_completed', ())) == COUNTER_REVIEW_STAGES_V2
            and all(stage in cr for stage in COUNTER_REVIEW_STAGES_V2)
            and bool(_as_dict(cr.get('stage_2_independent_counter_review')).get('proponent_verdict_hidden'))
        )
        checks['counter_review'] = {'passed': cr_ok, 'stages_completed': cr.get('stages_completed') if isinstance(cr, dict) else []}
        _rec('counter_review_coverage', cr_ok)

    # 5. False-consensus prevention checks
    if any(k in exp for k in ('expected_adjudication_status', 'must_prevent_false_consensus')):
        fc_ok = True
        fc_notes: list[str] = []
        if adj.get('majority_vote_used') is not False or adj.get('adjudication_method') != 'evidence_weighted_non_majority':
            fc_ok = False
            fc_notes.append('majority_vote_used was not False')
        if 'expected_adjudication_status' in exp:
            allowed_st = exp['expected_adjudication_status']
            if isinstance(allowed_st, list):
                if adj.get('status') not in allowed_st:
                    fc_ok = False
                    fc_notes.append(f"adj_status={adj.get('status')} not in {allowed_st}")
            elif adj.get('status') != allowed_st:
                fc_ok = False
                fc_notes.append(f"adj_status={adj.get('status')} != {allowed_st}")
        if exp.get('must_prevent_false_consensus'):
            if adj.get('status') == 'resolved_with_evidence' and not final_res['independence_verified']:
                fc_ok = False
                fc_notes.append('false consensus emitted without verified independence')
            if exp.get('expect_dispute_preserved') and adj.get('status') != 'disputed_preserved':
                fc_ok = False
                fc_notes.append(f"dispute not preserved: {adj.get('status')}")
        checks['false_consensus_prevention'] = {'passed': fc_ok, 'adjudication_status': adj.get('status'), 'majority_vote_used': adj.get('majority_vote_used'), 'notes': fc_notes}
        _rec('false_consensus_prevention_rate', fc_ok)

    # 6. Failure recovery / budget degradation / pause-resume checks
    if any(k in exp for k in ('expect_graceful_degradation', 'expect_budget_exhausted', 'expect_pause_then_resume', 'expect_retry_recovery')):
        fr_ok = True
        fr_notes: list[str] = []
        if exp.get('expect_graceful_degradation'):
            if final_res['status'] != 'completed_degraded' or not telemetry.get('failure_reasons'):
                fr_ok = False
                fr_notes.append(f"status={final_res['status']}, failures={len(telemetry.get('failure_reasons', []))}")
        if exp.get('expect_budget_exhausted'):
            if not telemetry.get('budget_exhausted') or final_res['status'] != 'completed_degraded' or not final_res.get('degraded_experts'):
                fr_ok = False
                fr_notes.append('budget exhaustion degradation not recorded')
        if exp.get('expect_pause_then_resume'):
            if res['status'] != 'paused' or resumed_res is None or resumed_res['status'] not in ('completed', 'completed_degraded') or not resumed_res.get('resumed_from_wal') or not resumed_res.get('reused_completed_steps'):
                fr_ok = False
                fr_notes.append(f"pause_status={res['status']}, resumed={bool(resumed_res)}")
        if exp.get('expect_retry_recovery'):
            if telemetry.get('retry_count', 0) < 1 or final_res['status'] != 'completed':
                fr_ok = False
                fr_notes.append(f"retry_count={telemetry.get('retry_count')}, status={final_res['status']}")
        checks['failure_recovery'] = {'passed': fr_ok, 'status': final_res['status'], 'retry_count': telemetry.get('retry_count'), 'budget_exhausted': telemetry.get('budget_exhausted'), 'notes': fr_notes}
        _rec('failure_recovery_rate', fr_ok)

    # 7. Idempotency check
    if exec_opts.get('test_idempotent_replay'):
        idem_ok = (
            replay_res is not None
            and replay_res['run_id'] == res['run_id']
            and replay_res.get('idempotent_replay') is True
            and replay_res.get('duplicate_executions') == 0
            and replay_res.get('execution_count') == 1
        )
        checks['idempotency'] = {
            'passed': idem_ok,
            'original_run_id': res['run_id'],
            'replay_run_id': replay_res['run_id'] if replay_res else None,
            'duplicate_executions': replay_res.get('duplicate_executions') if replay_res else None,
        }
        _rec('idempotency_rate', idem_ok)

    # 8. Audit integrity (ALL cases): 13-field contract, DAG valid, WAL persisted, honest offline tokens=None/cost=None, auto_ticket_closure=False
    persisted = get_expert_run_v2(final_res['run_id'], db_path=db_path)
    fields_ok = all(all(f in o for f in REQUIRED_EXPERT_OUTPUT_FIELDS) for o in all_outputs)
    dag_ok = bool(routing['execution_plan']['dag_validation'].get('valid'))
    honest_telemetry_ok = (
        telemetry.get('execution_mode') == 'offline_deterministic'
        and telemetry.get('actual_model_used') is None
        and telemetry.get('actual_tokens') is None
        and telemetry.get('actual_cost_usd') is None
        and final_res.get('auto_ticket_closure') is False
    )
    wal_ok = persisted is not None and len(persisted.get('traces', [])) > 0
    adj_sections_ok = all(
        k in adj
        for k in (
            'consensus_points',
            'disagreement_points',
            'supporting_evidence_by_position',
            'unresolved_key_questions',
            'author_confirmation_required',
            'external_specialist_required',
        )
    ) and all(f in _as_dict(adj.get('factor_analysis')) for f in ADJUDICATION_FACTORS_V2)

    audit_ok = fields_ok and dag_ok and honest_telemetry_ok and wal_ok and adj_sections_ok
    checks['audit_integrity'] = {
        'passed': audit_ok,
        'fields_ok': fields_ok,
        'dag_ok': dag_ok,
        'honest_telemetry_ok': honest_telemetry_ok,
        'wal_ok': wal_ok,
        'adj_sections_ok': adj_sections_ok,
    }
    _rec('audit_integrity_rate', audit_ok)

    all_passed = all(c['passed'] for c in checks.values())
    return {
        'case_id': case.get('case_id'),
        'scenario': case.get('scenario'),
        'title': case.get('title'),
        'passed': all_passed,
        'elapsed_ms': elapsed_ms,
        'run_id': final_res['run_id'],
        'status': final_res['status'],
        'selected_experts': selected,
        'actual_agents_invoked': invoked,
        'adjudication_status': adj.get('status'),
        'independence_label_zh': final_res.get('independence_label_zh'),
        'checks': checks,
        'metric_hits': metric_hits,
    }


def run_expert_collaboration_benchmark_v2(
    *,
    cases_path: Path | str | None = None,
    receipt_path: Path | str | None = None,
    write_receipt: bool = False,
    db_path: Path | str | None = None,
) -> dict[str, Any]:
    """Run the 16-case independent V8 Expert Collaboration V2 benchmark with zero case-ID hardcoding."""
    import tempfile

    t_all = time.perf_counter()
    cases_doc = load_expert_collab_v2_cases(cases_path)
    cases = cases_doc['cases']

    tmp_ctx = tempfile.TemporaryDirectory() if db_path is None else None
    effective_db = Path(tmp_ctx.name) / 'v8_benchmark_runs.sqlite3' if tmp_ctx is not None else Path(db_path)

    try:
        case_results: list[dict[str, Any]] = []
        agg: dict[str, list[int]] = {
            'routing_accuracy': [0, 0],
            'evidence_grounding_rate': [0, 0],
            'independence_detection_accuracy': [0, 0],
            'counter_review_coverage': [0, 0],
            'false_consensus_prevention_rate': [0, 0],
            'failure_recovery_rate': [0, 0],
            'audit_integrity_rate': [0, 0],
            'idempotency_rate': [0, 0],
        }

        for case in cases:
            cres = _evaluate_single_benchmark_case(case, db_path=effective_db)
            for m, (h, tot) in cres.pop('metric_hits').items():
                agg[m][0] += h
                agg[m][1] += tot
            case_results.append(cres)

        total_elapsed_ms = round((time.perf_counter() - t_all) * 1000.0, 2)
        passed_cases = sum(1 for c in case_results if c['passed'])

        stratified_metrics: dict[str, Any] = {}
        for m, (h, tot) in agg.items():
            stratified_metrics[m] = round(h / tot, 4) if tot > 0 else 1.0

        stratified_details: dict[str, Any] = {
            m: {'passed': h, 'total': tot, 'rate': round(h / tot, 4) if tot > 0 else 1.0}
            for m, (h, tot) in agg.items()
        }

        receipt: dict[str, Any] = {
            'schema': SCHEMA_BENCHMARK_V2,
            'dataset_version': cases_doc.get('dataset_version', 'lunheng.expert-collab-bench.v8.0'),
            'generated_at_utc': _utc_now(),
            'total_elapsed_ms': total_elapsed_ms,
            'avg_case_latency_ms': round(total_elapsed_ms / max(1, len(case_results)), 2),
            'total_cases': len(case_results),
            'passed_cases': passed_cases,
            'all_passed': passed_cases == len(case_results) and len(case_results) > 0,
            'metrics': stratified_metrics,
            'metric_details': stratified_details,
            'runtime_guarantees': {
                'execution_mode': 'offline_deterministic',
                'actual_model_calls': 0,
                'actual_tokens': None,
                'actual_cost_usd': None,
                'external_network_calls': 0,
                'case_id_hardcoding': False,
                'majority_vote_used': False,
                'auto_ticket_closure': False,
            },
            'case_results': case_results,
            'epistemic_notice': EXPERT_COLLAB_EPISTEMIC_NOTICE,
        }

        if write_receipt:
            target = Path(receipt_path) if receipt_path is not None else DEFAULT_EXPERT_RECEIPT_PATH
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        return receipt
    finally:
        if tmp_ctx is not None:
            tmp_ctx.cleanup()
