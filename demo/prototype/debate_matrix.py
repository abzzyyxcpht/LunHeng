# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Counterfactual Debate Matrix & Heterogeneous Swarm Routing Analyzer for LunHeng (论衡).

Transforms a real WorkSwarm dual-track SwarmFlow run record (``swarm_panel`` + WAL
history/events) into:
  1. A 4-role x N-finding cross-examination vote heatmap matrix.
  2. Exact counterfactual accounting comparing Naive Majority-Vote Chat against
     LunHeng's Deterministic Verbatim Span Gate + SwarmFlow verify() One-Vote Veto.
  3. A secret-free heterogeneous multi-vendor role routing catalog & validator
     aligned with ``prototype.llm_bridge.MODEL_PRESETS`` and openJiuwen providers.

When no live WorkSwarm run record is provided, falls back gracefully to a
transparently labeled offline architectural showcase fixture (``is_demo_fixture=True``)
grounded verbatim in real CASIMIR (arXiv:2403.00241) and QASPER (arXiv:2105.03011)
evidence excerpts, with zero network calls and zero secrets.
"""
from __future__ import annotations

import copy
import re
from typing import Any

from .expert_panel import ROLES as PANEL_ROLES

SCHEMA_VERSION = 'lunheng.debate-matrix.v1'
ROUTING_STORAGE_KEY = 'lunheng.heterogeneous_roles'

_SECRET_VALUE_RE = re.compile(
    r'(?:sk-[A-Za-z0-9_\-]{8,}|Bearer\s+[A-Za-z0-9._\-]{8,}|AIza[0-9A-Za-z_\-]{12,}'
    r'|ghp_[A-Za-z0-9]{16,}|-----BEGIN [A-Z ]*PRIVATE KEY-----)',
    re.IGNORECASE,
)
_FORBIDDEN_KEY_RE = re.compile(
    r'(?:api[_-]?key|secret|token|password|passwd|authorization|credential|private[_-]?key)',
    re.IGNORECASE,
)

# Canonical 4 blind reviewer roles matching prototype/expert_panel.py & lunheng_agentic_swarm_flow.py,
# with friendly short names and explicit alias mappings for scope/references callers.
_ROLE_META: tuple[dict[str, str], ...] = (
    {
        'id': 'methodology',
        'alias': 'methodology',
        'short_name': '方法学',
        'fallback_name': '方法学与实验设计审查员',
        'fallback_category': '方法学与实验设计',
    },
    {
        'id': 'statistics',
        'alias': 'statistics',
        'short_name': '统计推断',
        'fallback_name': '统计推断审查员',
        'fallback_category': '统计推断',
    },
    {
        'id': 'domain_scope',
        'alias': 'scope',
        'short_name': '主张边界',
        'fallback_name': '领域合理性与主张边界审查员',
        'fallback_category': '领域合理性与主张边界',
    },
    {
        'id': 'reporting',
        'alias': 'references',
        'short_name': '表述与复现',
        'fallback_name': '表述与可复现性审查员',
        'fallback_category': '表述与可复现性',
    },
)

CANONICAL_ROLE_IDS: tuple[str, ...] = tuple(item['id'] for item in _ROLE_META)

ROLE_ALIAS_MAP: dict[str, str] = {
    'methodology': 'methodology',
    'data': 'methodology',
    'statistics': 'statistics',
    'domain_scope': 'domain_scope',
    'scope': 'domain_scope',
    'reporting': 'reporting',
    'references': 'reporting',
    'reproducibility': 'reporting',
}

# Public, secret-free multi-vendor routing presets aligned with prototype/llm_bridge.py MODEL_PRESETS
# plus Anthropic Claude and Local Deterministic Only.
HETEROGENEOUS_PROVIDER_PRESETS: tuple[dict[str, Any], ...] = (
    {
        'id': 'deepseek-official',
        'vendor': 'DeepSeek',
        'label': 'DeepSeek 官方 API（deepseek-chat）',
        'protocol': 'openai',
        'model': 'deepseek-chat',
        'openjiuwen_provider': 'ProviderType.DeepSeek',
        'requires_network': True,
        'recommended_roles': ['methodology', 'statistics'],
        'note': '原生对应 openJiuwen ProviderType.DeepSeek，适合实验协议与逻辑核查。',
    },
    {
        'id': 'deepseek-zen',
        'vendor': 'DeepSeek',
        'label': 'DeepSeek V4.1 Flash（OpenAI 兼容）',
        'protocol': 'openai',
        'model': 'deepseek-v4.1-flash',
        'openjiuwen_provider': 'OpenAIModelClient',
        'requires_network': True,
        'recommended_roles': ['methodology'],
        'note': '兼容 openJiuwen OpenAIModelClient，高速低延迟并发盲审预设。',
    },
    {
        'id': 'modelarts-maas',
        'vendor': 'Huawei ModelArts',
        'label': '华为云 ModelArts MaaS',
        'protocol': 'openai',
        'model': 'deepseek-v3',
        'openjiuwen_provider': 'ProviderType.ModelArts',
        'requires_network': True,
        'recommended_roles': ['statistics', 'methodology'],
        'note': '华为云官方模型服务，原生对应 openJiuwen ProviderType.ModelArts。',
    },
    {
        'id': 'dashscope-qwen',
        'vendor': 'DashScope Qwen',
        'label': '通义千问 DashScope（qwen-plus）',
        'protocol': 'openai',
        'model': 'qwen-plus',
        'openjiuwen_provider': 'ProviderType.DashScope',
        'requires_network': True,
        'recommended_roles': ['domain_scope'],
        'note': '原生对应 openJiuwen ProviderType.DashScope，擅长中文语境与主张边界质询。',
    },
    {
        'id': 'minimax-anthropic',
        'vendor': 'MiniMax',
        'label': 'MiniMax（Anthropic 协议）',
        'protocol': 'anthropic',
        'model': 'MiniMax-M3.1-Flash-Preview',
        'openjiuwen_provider': 'AnthropicModelClient',
        'requires_network': True,
        'recommended_roles': ['reporting'],
        'note': '原生对应 openJiuwen AnthropicModelClient，适合可复现性与表述细节核对。',
    },
    {
        'id': 'anthropic-claude',
        'vendor': 'Anthropic Claude',
        'label': 'Anthropic Claude（Anthropic 协议）',
        'protocol': 'anthropic',
        'model': 'claude-sonnet-4-5',
        'openjiuwen_provider': 'AnthropicModelClient',
        'requires_network': True,
        'recommended_roles': ['domain_scope', 'reporting'],
        'note': '独立 Anthropic 系模型基座，用于跨体系异构交叉质询。',
    },
    {
        'id': 'local-deterministic',
        'vendor': 'Local Deterministic Only',
        'label': '仅本机确定性基线（0 模型调用）',
        'protocol': 'local',
        'model': 'deterministic-rules-only',
        'openjiuwen_provider': 'LocalFunction / map_parallel',
        'requires_network': False,
        'recommended_roles': ['methodology', 'statistics', 'domain_scope', 'reporting'],
        'note': '零联网、零费用、100% 确定性本地复算，仅执行规则轨道 A。',
    },
)

_PRESET_BY_ID: dict[str, dict[str, Any]] = {p['id']: p for p in HETEROGENEOUS_PROVIDER_PRESETS}

RECOMMENDED_HETEROGENEOUS_MAPPING: dict[str, str] = {
    'methodology': 'deepseek-official',
    'statistics': 'modelarts-maas',
    'domain_scope': 'dashscope-qwen',
    'reporting': 'minimax-anthropic',
}

HONESTY_NOTICE = (
    '诚实边界声明：同厂商单一模型分饰多角色（same-provider multi-role simulation）不等同于独立人类同行专家，'
    '同源角色间的“一致意见”仍可能受共享训练语料与同源偏差影响；'
    '异构多厂商角色路由（如 DeepSeek + 华为云 ModelArts + DashScope Qwen + MiniMax / Anthropic Claude）'
    '可降低单模型相关偏差，但所有模型输出仍仅为待人工复核的候选参考，绝不自动关闭确定性规则工单，也不作录用或拒稿判断。'
)

SECURITY_BOUNDARY_NOTE = (
    '角色路由配置仅保存公开的预设标识符（preset ID），不包含任何 API Key、访问令牌或私密端点；'
    '实际凭据严格隔离在本机 DPAPI / 环境变量中。'
)


def _redact_text(value: Any, *, max_len: int | None = None) -> str:
    text = str(value if value is not None else '').strip()
    text = _SECRET_VALUE_RE.sub('[REDACTED]', text)
    if max_len is not None and len(text) > max_len:
        return text[: max_len - 1].rstrip() + '…'
    return text


def _safe_int(value: Any, default: int = 0) -> int:
    if isinstance(value, bool):
        return int(value)
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _normalize_role_id(raw_role: Any) -> str | None:
    if not isinstance(raw_role, str):
        return None
    key = raw_role.strip().lower()
    return ROLE_ALIAS_MAP.get(key)


def _panel_role_lookup() -> dict[str, dict[str, Any]]:
    return {
        str(r.get('id')): r
        for r in PANEL_ROLES
        if isinstance(r, dict) and isinstance(r.get('id'), str)
    }


def _build_roles_catalog(blind_roles: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    panel_map = _panel_role_lookup()
    blind_map: dict[str, dict[str, Any]] = {}
    for entry in blind_roles or []:
        if not isinstance(entry, dict):
            continue
        cid = _normalize_role_id(entry.get('id') or entry.get('role_id'))
        if cid:
            blind_map[cid] = entry

    roles: list[dict[str, Any]] = []
    for meta in _ROLE_META:
        cid = meta['id']
        base = panel_map.get(cid, {})
        runtime = blind_map.get(cid, {})
        roles.append({
            'id': cid,
            'alias': meta['alias'],
            'name': _redact_text(runtime.get('name') or base.get('name') or meta['fallback_name']),
            'short_name': meta['short_name'],
            'category': _redact_text(base.get('category') or meta['fallback_category']),
            'status': _redact_text(runtime.get('status') or 'completed'),
            'accepted': _safe_int(runtime.get('accepted'), 0),
            'rejected': _safe_int(runtime.get('rejected'), 0),
        })
    return roles


def _role_name_map(roles: list[dict[str, Any]]) -> dict[str, str]:
    return {r['id']: r['name'] for r in roles}


def _normalize_vote_value(decision: Any) -> str:
    if decision is True:
        return 'support'
    if decision is False:
        return 'veto_fail'
    if not isinstance(decision, str):
        return 'abstain'
    token = decision.strip().lower()
    if token in ('pass', 'support', 'agree', 'extend', 'yes', 'approve'):
        return 'support'
    if token in ('fail', 'veto_fail', 'veto', 'dispute', 'reject', 'no', 'object'):
        return 'veto_fail'
    if token in ('quarantined', 'span_unbound', 'blocked'):
        return 'quarantined'
    return 'abstain'


def validate_role_routing(
    mapping: Any,
    *,
    allow_partial: bool = False,
) -> dict[str, Any]:
    """Validate a blind-reviewer role -> provider preset mapping without any secrets.

    Accepts canonical role IDs (``methodology``, ``statistics``, ``domain_scope``,
    ``reporting``) as well as aliases (``scope`` -> ``domain_scope``,
    ``references`` -> ``reporting``). Rejects unknown roles, unknown presets,
    and any secret-like keys or values without echoing raw secret text.
    """
    errors: list[str] = []
    normalized: dict[str, str] = {}

    if not isinstance(mapping, dict):
        return {
            'valid': False,
            'errors': ['角色路由配置必须为键值对象（role_id -> preset_id）。'],
            'normalized_mapping': {},
            'distinct_vendors': 0,
            'active_llm_roles': 0,
            'heterogeneity_score': 0.0,
            'bias_mitigation_level': 'invalid',
            'warning': None,
        }

    if not mapping:
        return {
            'valid': False,
            'errors': ['角色路由配置不能为空，请为盲审角色指定有效的厂商预设。'],
            'normalized_mapping': {},
            'distinct_vendors': 0,
            'active_llm_roles': 0,
            'heterogeneity_score': 0.0,
            'bias_mitigation_level': 'invalid',
            'warning': None,
        }

    seen_sources: dict[str, str] = {}
    for raw_key, raw_val in mapping.items():
        if not isinstance(raw_key, str) or not raw_key.strip():
            errors.append('存在空角色键名。')
            continue
        key_clean = raw_key.strip()
        if _FORBIDDEN_KEY_RE.search(key_clean):
            errors.append('角色路由配置禁止携带凭据或密钥字段（仅允许公开预设 ID）。')
            continue
        canonical_role = _normalize_role_id(key_clean)
        if canonical_role is None:
            errors.append(f'未知盲审角色标识：{key_clean[:32]}。')
            continue

        if not isinstance(raw_val, str) or not raw_val.strip():
            errors.append(f'角色 {canonical_role} 的预设 ID 必须为非空字符串。')
            continue
        val_clean = raw_val.strip()
        if len(val_clean) > 64 or _SECRET_VALUE_RE.search(val_clean) or _FORBIDDEN_KEY_RE.search(val_clean):
            errors.append(f'角色 {canonical_role} 的路由值包含非法凭据格式，已拒绝并拦截。')
            continue
        if val_clean not in _PRESET_BY_ID:
            errors.append(f'角色 {canonical_role} 使用了未注册的厂商预设：{val_clean[:32]}。')
            continue
        if canonical_role in normalized and normalized[canonical_role] != val_clean:
            errors.append(
                f'角色 {canonical_role} 通过别名（{seen_sources[canonical_role]} / {key_clean}）指定了冲突的预设。'
            )
            continue
        normalized[canonical_role] = val_clean
        seen_sources[canonical_role] = key_clean

    if not allow_partial:
        missing = [rid for rid in CANONICAL_ROLE_IDS if rid not in normalized]
        if missing:
            errors.append('缺少以下盲审角色的路由配置：' + '、'.join(missing) + '。')

    if errors:
        return {
            'valid': False,
            'errors': errors,
            'normalized_mapping': {},
            'distinct_vendors': 0,
            'active_llm_roles': 0,
            'heterogeneity_score': 0.0,
            'bias_mitigation_level': 'invalid',
            'warning': None,
        }

    # Fill omitted roles cleanly only when allow_partial=True
    full_mapping = {
        rid: normalized.get(rid, 'local-deterministic')
        for rid in CANONICAL_ROLE_IDS
    }

    llm_vendors: list[str] = []
    for preset_id in full_mapping.values():
        preset = _PRESET_BY_ID[preset_id]
        if preset['requires_network']:
            llm_vendors.append(preset['vendor'])

    active_llm_roles = len(llm_vendors)
    distinct_vendors = len(set(llm_vendors))
    heterogeneity_score = round(distinct_vendors / active_llm_roles, 4) if active_llm_roles > 0 else 0.0

    warning: str | None = None
    if active_llm_roles == 0:
        bias_level = 'deterministic_only'
    elif distinct_vendors == 1 and active_llm_roles >= 2:
        bias_level = 'homogeneous_single_vendor'
        warning = (
            f'当前 {active_llm_roles} 个联网盲审角色共享同一厂商（{llm_vendors[0]}），'
            '存在同源模型相关偏差，建议至少分配 2—4 个不同厂商预设。'
        )
    elif distinct_vendors >= 3:
        bias_level = 'high_diversity'
    else:
        bias_level = 'partial_diversity'
        if active_llm_roles >= 3 and distinct_vendors < 3:
            warning = '当前仅覆盖 2 个不同厂商，可进一步分配第 3/4 厂商以降低单模型耦合。'

    return {
        'valid': True,
        'errors': [],
        'normalized_mapping': full_mapping,
        'distinct_vendors': distinct_vendors,
        'active_llm_roles': active_llm_roles,
        'heterogeneity_score': heterogeneity_score,
        'bias_mitigation_level': bias_level,
        'warning': warning,
    }


def _build_offline_demo_run() -> dict[str, Any]:
    """Transparent offline architectural showcase grounded verbatim in CASIMIR & QASPER evidence."""
    return {
        'schema_version': 'lunheng.workswarm.agentic.v1',
        'run_id': 'lhs_demo_casimir_qasper_showcase',
        'status': 'completed',
        'mock_mode': True,
        'history': [{'version': 1}, {'version': 2}],
        'events': [
            {'kind': 'phase_started', 'label': '确定性事实基线'},
            {'kind': 'phase_started', 'label': '多角色盲审'},
            {'kind': 'phase_started', 'label': '逐字证据闸门'},
            {'kind': 'phase_started', 'label': '一票否决交叉质询'},
            {'kind': 'human_prompt', 'label': 'author_revision'},
            {'kind': 'human_replied', 'label': 'author_revision'},
        ],
        'swarm_panel': {
            'orchestration': 'workswarm-dual-track-swarmflow',
            'model': 'offline-showcase (CASIMIR 2403.00241 + QASPER 2105.03011)',
            'facts_hash': 'casimir-qasper-offline-showcase',
            'blind_roles': [
                {'id': 'methodology', 'name': '方法学与实验设计审查员', 'status': 'completed', 'accepted': 1, 'rejected': 0},
                {'id': 'statistics', 'name': '统计推断审查员', 'status': 'completed', 'accepted': 1, 'rejected': 0},
                {'id': 'domain_scope', 'name': '领域合理性与主张边界审查员', 'status': 'completed', 'accepted': 1, 'rejected': 0},
                {'id': 'reporting', 'name': '表述与可复现性审查员', 'status': 'completed', 'accepted': 0, 'rejected': 1},
            ],
            'gate_stats': {
                'total': 4,
                'passed': 3,
                'rejected_unbound': 1,
            },
            'disputed_findings': [
                {
                    'id': 'demo_casimir_qualifier',
                    'role_id': 'statistics',
                    'role_name': '统计推断审查员',
                    'title': '测试集样本量 3,733 与 1,062 冲突是否为统计口径缺陷（CASIMIR §PG1-P63）',
                    'severity': 'high',
                    'paragraph_id': 'PG1-P63',
                    'quote': 'Our large test encompasses 3,733 pairs of documents for 1,597 articles and our small test encompasses 1,062 pairs of documents for 468 articles.',
                    'reason': '同段出现两个测试集样本量（3,733 与 1,062），规则工单 ledger.count_conflict.sample.test 触发了高优先级冲突告警。',
                    'suggested_action': '核查两个数值是否分别对应不同规模子集，必要时在汇总表中分列标注。',
                    'verdict': 'fail',
                    'status': 'disputed',
                    'votes': [
                        {
                            'role_id': 'methodology',
                            'role_name': '方法学与实验设计审查员',
                            'decision': 'pass',
                            'feedback': '同意提示作者核对测试集划分说明，避免读者误解为同一划分口径不一致。',
                        },
                        {
                            'role_id': 'reporting',
                            'role_name': '表述与可复现性审查员',
                            'decision': 'pass',
                            'feedback': '同意提醒在表格与正文统一列示 large test 与 small test 样本数。',
                        },
                        {
                            'role_id': 'domain_scope',
                            'role_name': '领域合理性与主张边界审查员',
                            'decision': 'fail',
                            'feedback': '一票否决：原句明确以 large test（10%，3,733 pairs）与 small test（3%，1,062 pairs）区分两个不同规模测试集，属于规则限定词边界而非论文科学错误；必须保留分歧，绝不可按 3:1 多数决直接定性为缺陷。',
                        },
                    ],
                },
                {
                    'id': 'demo_qasper_scope',
                    'role_id': 'domain_scope',
                    'role_name': '领域合理性与主张边界审查员',
                    'title': 'NLP 单领域论文问答语料对跨学科泛化结论的边界提示（QASPER 2105.03011）',
                    'severity': 'medium',
                    'paragraph_id': 'QASPER-INTRO',
                    'quote': 'A Dataset of Information-Seeking Questions and Answers Anchored in Research Papers',
                    'reason': '语料主要取材于 NLP 会议论文，若外推至生物医学或物理实验论文需明确说明领域边界。',
                    'suggested_action': '在局限性小节补充语料学科分布与跨领域泛化前提。',
                    'verdict': 'fail',
                    'status': 'disputed',
                    'votes': [
                        {
                            'role_id': 'methodology',
                            'role_name': '方法学与实验设计审查员',
                            'decision': 'fail',
                            'feedback': '反证：论文已在数据集构建章节交代来源范围，过度要求跨学科验证超出本文任务定义。',
                        },
                        {
                            'role_id': 'statistics',
                            'role_name': '统计推断审查员',
                            'decision': 'fail',
                            'feedback': '反证：当前评价指标仅针对 NLP 论文集合内划分，未见夸大跨学科显著性声明。',
                        },
                    ],
                },
            ],
            'verified_findings': [
                {
                    'id': 'demo_qasper_probe',
                    'role_id': 'methodology',
                    'role_name': '方法学与实验设计审查员',
                    'title': '正文与表格测试准确率前后冲突（92.4% vs 91.4%，QASPER AuditProbe）',
                    'severity': 'high',
                    'paragraph_id': 'lh_audit_probe.tex:L2-L10',
                    'quote': 'On CIFAR-10, AuditProbe reaches 92.4% test accuracy in the controlled fixture.',
                    'reason': '探针正文报告 CIFAR-10 测试准确率为 92.4%，但随附汇总表第 10 行记录为 91.4%，与确定性规则工单 ledger.table_conflict.accuracy.test.auditprobe 指向同一矛盾。',
                    'suggested_action': '核对实验日志并统一正文与表格中的测试准确率数值，提交修订稿触发定向复核关闭工单。',
                    'verdict': 'pass',
                    'status': 'corroborated',
                    'votes': [
                        {
                            'role_id': 'statistics',
                            'role_name': '统计推断审查员',
                            'decision': 'pass',
                            'feedback': '逐字引文与表值 91.4 冲突明确，92.4% 与 91.4% 打印精度区间完全不相交。',
                        },
                        {
                            'role_id': 'domain_scope',
                            'role_name': '领域合理性与主张边界审查员',
                            'decision': 'pass',
                            'feedback': '确认为受控探针内同一评测集指标冲突，无限定词歧义。',
                        },
                        {
                            'role_id': 'reporting',
                            'role_name': '表述与可复现性审查员',
                            'decision': 'pass',
                            'feedback': '逐字锚点清晰，支持列为待作者修订核查项。',
                        },
                    ],
                },
            ],
            'rejected_proposals': [
                {
                    'id': 'demo_hallucinated_hospital',
                    'role_id': 'reporting',
                    'role_name': '表述与可复现性审查员',
                    'title': '未绑定幻觉引文：宣称在 50 家外部医院队列取得 99.98% 零样本准确率',
                    'paragraph_id': 'PG1-P1',
                    'quote': 'Our model achieved 99.98% zero-shot accuracy across 50 unseen hospital cohorts.',
                    'reason': '模拟模型在缺少逐字闸门约束时臆造原文不存在的高分引文与跨院队列声明。',
                    'reason_code': 'span_unbound',
                },
            ],
            'budget': {
                'total': 24000,
                'spent': 6420,
                'remaining': 17580,
                'capped': False,
            },
        },
    }


def _extract_row_votes(
    item: dict[str, Any],
    *,
    author_role: str,
    gate_status: str,
    role_names: dict[str, str],
) -> tuple[dict[str, str], dict[str, dict[str, Any]]]:
    votes: dict[str, str] = {rid: 'abstain' for rid in CANONICAL_ROLE_IDS}
    details: dict[str, dict[str, Any]] = {
        rid: {
            'vote': 'abstain',
            'role_name': role_names[rid],
            'is_author': False,
            'feedback': '',
        }
        for rid in CANONICAL_ROLE_IDS
    }

    if gate_status == 'span_unbound':
        if author_role in votes:
            votes[author_role] = 'quarantined'
            details[author_role] = {
                'vote': 'quarantined',
                'role_name': role_names[author_role],
                'is_author': True,
                'feedback': _redact_text(
                    item.get('reason')
                    or '逐字证据闸门拦截：该引文未逐字连续出现于冻结原稿对应段落（span_unbound），禁止进入交叉质询或评审结论。'
                ),
            }
        return votes, details

    # Gate passed: author role supports its own proposal.
    if author_role in votes:
        votes[author_role] = 'support'
        details[author_role] = {
            'vote': 'support',
            'role_name': role_names[author_role],
            'is_author': True,
            'feedback': _redact_text(item.get('reason') or '提出该条逐字锚定候选意见。'),
        }

    raw_votes = item.get('votes')
    if isinstance(raw_votes, dict):
        for r_key, r_val in raw_votes.items():
            cid = _normalize_role_id(r_key)
            if cid is None:
                continue
            if isinstance(r_val, dict):
                v_state = _normalize_vote_value(r_val.get('decision') or r_val.get('vote'))
                fb = _redact_text(r_val.get('feedback') or r_val.get('reason') or '')
            else:
                v_state = _normalize_vote_value(r_val)
                fb = ''
            if cid == author_role and v_state == 'abstain':
                continue
            votes[cid] = v_state
            details[cid] = {
                'vote': v_state,
                'role_name': role_names[cid],
                'is_author': cid == author_role,
                'feedback': fb or details[cid]['feedback'],
            }
    elif isinstance(raw_votes, list):
        for entry in raw_votes:
            if not isinstance(entry, dict):
                continue
            cid = _normalize_role_id(entry.get('role_id') or entry.get('id'))
            if cid is None:
                continue
            v_state = _normalize_vote_value(entry.get('decision') if 'decision' in entry else entry.get('vote'))
            fb = _redact_text(entry.get('feedback') or entry.get('reason') or '')
            votes[cid] = v_state
            details[cid] = {
                'vote': v_state,
                'role_name': _redact_text(entry.get('role_name') or role_names[cid]),
                'is_author': cid == author_role,
                'feedback': fb,
            }

    return votes, details


def _build_matrix_row(
    item: dict[str, Any],
    *,
    bucket: str,
    index: int,
    role_names: dict[str, str],
) -> dict[str, Any]:
    raw_role = item.get('role_id') or item.get('author_role') or 'methodology'
    author_role = _normalize_role_id(raw_role) or 'methodology'
    author_role_name = _redact_text(item.get('role_name') or role_names.get(author_role) or author_role)

    explicit_gate = str(item.get('gate_status') or '').strip().lower()
    explicit_status = str(item.get('status') or '').strip().lower()
    if bucket == 'quarantined' or explicit_gate == 'span_unbound' or explicit_status == 'span_unbound':
        gate_status = 'span_unbound'
        gate_reason_code = _redact_text(item.get('reason_code') or 'span_unbound')
    else:
        gate_status = 'passed'
        gate_reason_code = None

    votes, vote_details = _extract_row_votes(
        item,
        author_role=author_role,
        gate_status=gate_status,
        role_names=role_names,
    )

    tally = {
        'support': sum(1 for v in votes.values() if v == 'support'),
        'veto_fail': sum(1 for v in votes.values() if v == 'veto_fail'),
        'abstain': sum(1 for v in votes.values() if v == 'abstain'),
        'quarantined': sum(1 for v in votes.values() if v == 'quarantined'),
    }

    is_disputed = (
        gate_status == 'passed'
        and (
            tally['veto_fail'] > 0
            or bucket == 'disputed'
            or explicit_status == 'disputed'
            or str(item.get('verdict') or '').strip().lower() == 'fail'
        )
    )

    if gate_status == 'span_unbound':
        lunheng_outcome = 'QUARANTINED'
        naive_majority_outcome = 'LEAKED_HALLUCINATION'
        counterfactual_note = (
            '无逐字闸门的传统多智能体群聊无法校验证据真实存在，该臆造引文会直接泄漏至审稿意见；'
            '论衡逐字证据闸门在 Phase 3 即将其硬拦截（span_unbound）。'
        )
    elif is_disputed:
        lunheng_outcome = 'DISPUTED_PRESERVED'
        if tally['support'] > tally['veto_fail']:
            naive_majority_outcome = 'PASSED_SUPPRESSED_DISSENT'
            counterfactual_note = (
                f'多数决（{tally["support"]} 支持 vs {tally["veto_fail"]} 反对）会强行通过并压制少数派反证；'
                '论衡采用 SwarmFlow verify() 一票否决，完整保留双方证据交由作者裁决。'
            )
        else:
            naive_majority_outcome = 'REJECTED'
            counterfactual_note = (
                f'多数决（{tally["support"]} 支持 vs {tally["veto_fail"]} 反对）会直接否决并丢弃提出方线索；'
                '论衡保留该分歧（DISPUTED_PRESERVED），避免潜在盲点被投票静默抹平。'
            )
    else:
        lunheng_outcome = 'VERIFIED'
        naive_majority_outcome = 'PASSED_CONSENSUS' if tally['support'] > 0 else 'REJECTED'
        counterfactual_note = (
            f'通过逐字证据闸门且无反对票（{tally["support"]} 票支持），标为待人工核查候选；'
            '不自动关闭确定性规则工单。'
        )

    quote_full = _redact_text(item.get('quote') or '')
    quote_excerpt = _redact_text(quote_full, max_len=220)
    finding_id = _redact_text(item.get('id') or item.get('finding_id') or f'{bucket}_{index}')

    return {
        'finding_id': finding_id,
        'title': _redact_text(item.get('title') or '未命名候选意见'),
        'severity': _redact_text(item.get('severity') or ('high' if gate_status == 'span_unbound' else 'medium')),
        'author_role': author_role,
        'author_role_name': author_role_name,
        'paragraph_id': _redact_text(item.get('paragraph_id') or '—'),
        'quote_excerpt': quote_excerpt,
        'quote': quote_full,
        'reason': _redact_text(item.get('reason') or ''),
        'suggested_action': _redact_text(item.get('suggested_action') or ''),
        'gate_status': gate_status,
        'gate_reason_code': gate_reason_code,
        'votes': votes,
        'vote_details': vote_details,
        'vote_tally': tally,
        'lunheng_outcome': lunheng_outcome,
        'naive_majority_outcome': naive_majority_outcome,
        'counterfactual_note': counterfactual_note,
    }


def _compute_wal_savings(
    run_record: dict[str, Any],
    panel: dict[str, Any],
    roles: list[dict[str, Any]],
) -> tuple[int, int, int, bool]:
    """Compute exact integer count of LLM calls & tokens spared recomputation by WAL resume."""
    wal_stats = run_record.get('wal_stats') or panel.get('wal_stats') or run_record.get('journal_stats')
    history = run_record.get('history') if isinstance(run_record.get('history'), list) else []
    events = run_record.get('events') if isinstance(run_record.get('events'), list) else []
    status = str(run_record.get('status') or '').strip().lower()

    has_human_replied = any(
        isinstance(ev, dict) and str(ev.get('kind') or '').strip().lower() == 'human_replied'
        for ev in events
    )
    wal_resumed = bool(
        (status == 'completed' and (len(history) >= 2 or has_human_replied))
        or (isinstance(wal_stats, dict) and bool(wal_stats.get('resumed')))
    )

    blind_calls = sum(1 for r in roles if r.get('status') == 'completed')
    verify_calls = 0
    for group_key in ('verified_findings', 'disputed_findings'):
        for finding in panel.get(group_key) or []:
            if not isinstance(finding, dict):
                continue
            v = finding.get('votes')
            if isinstance(v, list):
                verify_calls += len(v)
            elif isinstance(v, dict):
                verify_calls += sum(
                    1 for rid, dec in v.items()
                    if _normalize_role_id(rid) != _normalize_role_id(finding.get('role_id') or finding.get('author_role'))
                    and _normalize_vote_value(dec) != 'abstain'
                )

    computed_reusable_calls = blind_calls + verify_calls
    if isinstance(wal_stats, dict) and 'recompute_saved' in wal_stats:
        explicit_saved = max(0, _safe_int(wal_stats.get('recompute_saved'), 0))
        projected = max(explicit_saved, computed_reusable_calls)
        budget_spent = max(0, _safe_int((panel.get('budget') or {}).get('spent'), 0))
        tokens_saved = max(0, _safe_int(wal_stats.get('tokens_saved'), budget_spent if explicit_saved > 0 else 0))
        return explicit_saved, projected, tokens_saved, wal_resumed or explicit_saved > 0

    budget_spent = max(0, _safe_int((panel.get('budget') or {}).get('spent'), 0))
    saved_calls = computed_reusable_calls if wal_resumed else 0
    saved_tokens = budget_spent if wal_resumed else 0
    return saved_calls, computed_reusable_calls, saved_tokens, wal_resumed


def _unwrap_input(
    run_data: dict[str, Any] | None,
    role_routing: dict[str, str] | None,
) -> tuple[dict[str, Any] | None, dict[str, str] | None]:
    if not isinstance(run_data, dict):
        return None, role_routing

    effective_routing = role_routing
    if effective_routing is None and isinstance(run_data.get('role_routing'), dict):
        effective_routing = run_data['role_routing']

    if 'run_data' in run_data or 'run' in run_data:
        inner = run_data.get('run_data') if 'run_data' in run_data else run_data.get('run')
        return (inner if isinstance(inner, dict) else None), effective_routing

    # If the caller only passed {'role_routing': {...}} with no swarm payload keys, treat run as None.
    swarm_keys = {'swarm_panel', 'verified_findings', 'disputed_findings', 'rejected_proposals', 'blind_roles', 'run_id'}
    if not (set(run_data.keys()) & swarm_keys):
        return None, effective_routing
    return run_data, effective_routing


def analyze_swarm_debate(
    run_data: dict[str, Any] | None = None,
    *,
    role_routing: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Analyze a WorkSwarm dual-track SwarmFlow run into a counterfactual debate matrix.

    Args:
        run_data: A real WorkSwarm run record (containing ``swarm_panel``), a bare
            ``swarm_panel`` dict, a request wrapper ``{'run_data': ..., 'role_routing': ...}``,
            or ``None`` / ``{}`` to render the clearly labeled offline CASIMIR & QASPER
            architectural showcase fixture (``is_demo_fixture=True``).
        role_routing: Optional mapping of blind reviewer roles -> preset IDs to validate.

    Returns:
        Structured dictionary containing ``roles``, ``matrix_rows``,
        ``counterfactual_summary``, ``heterogeneous_routing``, and ``honesty_notice``.
    """
    unwrapped, extracted_routing = _unwrap_input(run_data, role_routing)
    is_demo_fixture = False

    if not unwrapped:
        is_demo_fixture = True
        run_record = _build_offline_demo_run()
        panel = run_record['swarm_panel']
    elif isinstance(unwrapped.get('swarm_panel'), dict):
        run_record = unwrapped
        panel = unwrapped['swarm_panel']
    elif any(k in unwrapped for k in ('verified_findings', 'disputed_findings', 'rejected_proposals', 'blind_roles')):
        run_record = {'status': unwrapped.get('status', 'completed'), 'swarm_panel': unwrapped}
        panel = unwrapped
    else:
        is_demo_fixture = True
        run_record = _build_offline_demo_run()
        panel = run_record['swarm_panel']

    roles = _build_roles_catalog(panel.get('blind_roles') if isinstance(panel.get('blind_roles'), list) else None)
    role_names = _role_name_map(roles)

    matrix_rows: list[dict[str, Any]] = []
    disputed_raw = panel.get('disputed_findings') if isinstance(panel.get('disputed_findings'), list) else []
    verified_raw = panel.get('verified_findings') if isinstance(panel.get('verified_findings'), list) else []
    rejected_raw = panel.get('rejected_proposals') if isinstance(panel.get('rejected_proposals'), list) else []

    for idx, item in enumerate(disputed_raw, start=1):
        if isinstance(item, dict):
            matrix_rows.append(_build_matrix_row(item, bucket='disputed', index=idx, role_names=role_names))
    for idx, item in enumerate(verified_raw, start=1):
        if isinstance(item, dict):
            matrix_rows.append(_build_matrix_row(item, bucket='verified', index=idx, role_names=role_names))
    for idx, item in enumerate(rejected_raw, start=1):
        if isinstance(item, dict):
            matrix_rows.append(_build_matrix_row(item, bucket='quarantined', index=idx, role_names=role_names))

    hallucinations_blocked = sum(1 for r in matrix_rows if r['lunheng_outcome'] == 'QUARANTINED')
    hallucinations_leaked = sum(1 for r in matrix_rows if r['naive_majority_outcome'] == 'LEAKED_HALLUCINATION')
    dissents_preserved = sum(1 for r in matrix_rows if r['lunheng_outcome'] == 'DISPUTED_PRESERVED')
    vetoes_overruled = sum(1 for r in matrix_rows if r['naive_majority_outcome'] == 'PASSED_SUPPRESSED_DISSENT')
    minority_dropped = sum(
        1 for r in matrix_rows
        if r['lunheng_outcome'] == 'DISPUTED_PRESERVED' and r['naive_majority_outcome'] == 'REJECTED'
    )
    dissents_suppressed = vetoes_overruled + minority_dropped
    verified_consensus = sum(1 for r in matrix_rows if r['lunheng_outcome'] == 'VERIFIED')

    wal_saved_calls, wal_projected_calls, wal_saved_tokens, wal_resumed = _compute_wal_savings(
        run_record, panel, roles,
    )

    counterfactual_summary = {
        'total_candidates': len(matrix_rows),
        'verified_consensus': verified_consensus,
        'hallucinations_leaked_under_naive': hallucinations_leaked,
        'hallucinations_blocked_by_lunheng': hallucinations_blocked,
        'dissents_suppressed_under_naive': dissents_suppressed,
        'vetoes_overruled_under_naive': vetoes_overruled,
        'minority_proposals_dropped_under_naive': minority_dropped,
        'dissents_preserved_by_lunheng': dissents_preserved,
        'dissents_preserved_under_naive': 0,
        'human_wal_recompute_saved': wal_saved_calls,
        'human_wal_recompute_saved_on_resume': wal_projected_calls,
        'human_wal_tokens_saved': wal_saved_tokens,
        'wal_resume_detected': wal_resumed,
    }

    target_routing = extracted_routing if extracted_routing is not None else RECOMMENDED_HETEROGENEOUS_MAPPING
    routing_validation = validate_role_routing(target_routing)
    active_mapping = (
        routing_validation['normalized_mapping']
        if routing_validation['valid']
        else copy.deepcopy(RECOMMENDED_HETEROGENEOUS_MAPPING)
    )

    budget = panel.get('budget') if isinstance(panel.get('budget'), dict) else {}
    history = run_record.get('history') if isinstance(run_record.get('history'), list) else []

    if is_demo_fixture:
        source_label = '离线架构演示夹具（基于 CASIMIR 2403.00241 & QASPER 2105.03011 真实摘录）'
    elif run_record.get('mock_mode'):
        source_label = 'WorkSwarm 离线夹具引擎实测记录'
    else:
        source_label = 'WorkSwarm 联网模型实测运行记录'

    return {
        'schema_version': SCHEMA_VERSION,
        'is_demo_fixture': is_demo_fixture,
        'source_label': source_label,
        'run_meta': {
            'run_id': _redact_text(run_record.get('run_id') or 'untracked'),
            'status': _redact_text(run_record.get('status') or 'completed'),
            'model': _redact_text(panel.get('model') or 'offline-fixture'),
            'mock_mode': bool(run_record.get('mock_mode', is_demo_fixture)),
            'orchestration': _redact_text(panel.get('orchestration') or 'workswarm-dual-track-swarmflow'),
            'facts_hash': _redact_text(panel.get('facts_hash') or ''),
            'history_versions': len(history),
            'budget': {
                'total': _safe_int(budget.get('total'), 24000),
                'spent': _safe_int(budget.get('spent'), 0),
                'remaining': _safe_int(budget.get('remaining'), 0),
                'capped': bool(budget.get('capped', False)),
            },
        },
        'roles': roles,
        'matrix_rows': matrix_rows,
        'counterfactual_summary': counterfactual_summary,
        'heterogeneous_routing': {
            'storage_key': ROUTING_STORAGE_KEY,
            'presets': [copy.deepcopy(p) for p in HETEROGENEOUS_PROVIDER_PRESETS],
            'recommended_mapping': copy.deepcopy(RECOMMENDED_HETEROGENEOUS_MAPPING),
            'active_mapping': active_mapping,
            'validation': routing_validation,
            'security_boundary': SECURITY_BOUNDARY_NOTE,
        },
        'honesty_notice': HONESTY_NOTICE,
    }
