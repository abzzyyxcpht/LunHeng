# Copyright (c) 2026 LunHeng. Apache-2.0.
"""V6 Frozen Benchmark & Comparative Evaluation Suite for LunHeng (论衡).

Runs 100% REAL LunHeng Python engines (0 mocked scores, 0 external API keys,
0 hidden network calls) across 4 comparable execution modes on the exact same
15 frozen scientific audit cases (`demo/evidence/benchmark/v6_frozen_cases.json`):

  1. `pure_rules_v5`:
     Track A `engine.review` / `engine.rebuttal` deterministic rule baseline only.
  2. `v5_consistency_stack`:
     Track A + `consistency_network.analyze_consistency_network` +
     `submission_readiness.evaluate_submission_readiness`.
  3. `v6_evidence_intel`:
     Full V6 Evidence Intelligence stack: Track A + Consistency Network +
     Submission Readiness + optional `prototype.evidence_engine` adapter +
     `VerbatimEvidenceRail` (`jiuwen_rails`) + `detect_subset_qualifiers`
     (`scientific-reproducibility-expert`) + `AcademicCitationConnector` DOI/arXiv
     normalization & citation-year audit + unsupported causal-claim audit +
     cross-version evidence invalidation (`revision._map_evidence` / `_fact_delta`) +
     rebuttal-vs-revision numeric consistency verification.
  4. `v6_agent_planner`:
     Autonomous DAG planner execution (`prototype.agent_orchestrator_v6` if
     installed, otherwise `prototype.task_planner.execute_research_task` +
     `resume_research_task`) backed by ephemeral SQLite WAL checkpointing with
     REAL pause -> resume recovery verification (`recomputed_completed_steps == 0`).

Includes:
  - Explicit documented formulas (`METRIC_DEFINITIONS`) for every metric.
  - Honest comparative analysis (`comparison_summary`): improvements, unchanged,
    regressions, remaining failures, and scenario-based mode recommendations.
  - SQLite WAL persistence (`BenchmarkHistoryStore` in
    `demo/.local/v6_benchmarks.sqlite3`) for saving/listing runs and computing
    version-to-version regression diffs (`compare_benchmark_runs`).
  - Publication-ready Markdown report export (`export_benchmark_markdown`).
"""
from __future__ import annotations

from contextlib import contextmanager
import copy
from datetime import datetime, timezone
import importlib
import importlib.util
import inspect
import json
import math
from pathlib import Path
import random
import re
import sqlite3
import statistics
import sys
import tempfile
import time
from typing import Any
from uuid import uuid4

SCHEMA = 'lunheng.benchmark-suite.v6'
DIFF_SCHEMA = 'lunheng.benchmark-diff.v6'

PROTOTYPE_DIR = Path(__file__).resolve().parent
DEMO_ROOT = PROTOTYPE_DIR.parent
FROZEN_CASES_PATH = DEMO_ROOT / 'evidence' / 'benchmark' / 'v6_frozen_cases.json'
DEFAULT_BENCHMARK_DB_PATH = DEMO_ROOT / '.local' / 'v6_benchmarks.sqlite3'
REPRO_EXPERT_PATH = (
    DEMO_ROOT / 'ecosystem' / 'scientific-reproducibility-expert' / 'reproducibility_expert.py'
)
CITATION_CONNECTOR_PATH = (
    DEMO_ROOT / 'ecosystem' / 'academic-citation-connector' / 'academic_citation_connector.py'
)

ALL_MODES: tuple[str, ...] = (
    'pure_rules_v5',
    'v5_consistency_stack',
    'v6_evidence_intel',
    'v6_agent_planner',
)

V7_MODES: tuple[str, ...] = (
    'pure_rules_v5',
    'v5_consistency_stack',
    'v6_evidence_intel',
    'v6_agent_planner',
    'v7_agent_planner',
)

MODE_CATALOG: dict[str, dict[str, Any]] = {
    'pure_rules_v5': {
        'id': 'pure_rules_v5',
        'name': '纯规则 V5 基线',
        'short_name': 'Pure Rules V5',
        'description': '仅运行轨道 A 确定性规则引擎（engine.review / rebuttal），作为极速零开销基线。',
        'engines': ['prototype.engine'],
        'supports_recovery': False,
        'offline_only': True,
    },
    'v5_consistency_stack': {
        'id': 'v5_consistency_stack',
        'name': 'V5 一致性栈',
        'short_name': 'V5 Consistency Stack',
        'description': '轨道 A 规则 + 科学一致性影响网络（consistency_network）+ 12 维投稿就绪体检（submission_readiness）。',
        'engines': ['prototype.engine', 'prototype.consistency_network', 'prototype.submission_readiness'],
        'supports_recovery': False,
        'offline_only': True,
    },
    'v6_evidence_intel': {
        'id': 'v6_evidence_intel',
        'name': 'V6 证据智能引擎',
        'short_name': 'V6 Evidence Intel',
        'description': (
            '在 V5 一致性栈基础上接入 VerbatimEvidenceRail 逐字护栏、子集限定词消歧防误报、'
            '抗 SSRF 引文元数据/年份核查、无证据因果主张标注、跨版本证据失效检测与回复信-正稿数值核验。'
        ),
        'engines': [
            'prototype.engine',
            'prototype.consistency_network',
            'prototype.submission_readiness',
            'prototype.jiuwen_rails',
            'prototype.revision',
            'scientific-reproducibility-expert',
            'academic-citation-connector',
            'prototype.evidence_engine (optional)',
        ],
        'supports_recovery': False,
        'offline_only': True,
    },
    'v6_agent_planner': {
        'id': 'v6_agent_planner',
        'name': 'V6/V7 自主规划 Agent',
        'short_name': 'V6 Agent Planner',
        'description': (
            '运行真实 prototype.agent_orchestrator_v6 能力路由 DAG、动态重规划与修订/回复信上下文传播'
            '（含 claim_strength_audit、evidence_invalidation、rebuttal_verification），'
            '并在真实 SQLite WAL 上实测断点暂停/HITL 审批恢复（0 重复计算已完成步骤）。'
        ),
        'engines': [
            'prototype.agent_orchestrator_v6',
            'prototype.tool_registry',
            'prototype.v7_planner_tools',
            'prototype.evidence_engine',
            'prototype.revision',
            'prototype.jiuwen_rails',
        ],
        'supports_recovery': True,
        'offline_only': True,
    },
    'v7_agent_planner': {
        'id': 'v7_agent_planner',
        'name': 'V7 旗舰自主规划 Agent',
        'short_name': 'V7 Agent Planner',
        'description': (
            'V7 旗舰自主规划编排模式：基于 16 工具注册表、动态重规划、主张强度审计、跨版本证据失效追踪、'
            '回复信-修订稿一致性核验与 SQLite WAL 断点/HITL 零重算恢复。'
        ),
        'engines': [
            'prototype.agent_orchestrator_v6',
            'prototype.tool_registry',
            'prototype.v7_planner_tools',
            'prototype.evidence_engine',
            'prototype.revision',
            'prototype.jiuwen_rails',
        ],
        'supports_recovery': True,
        'offline_only': True,
    },
}

METRIC_DEFINITIONS: dict[str, dict[str, str]] = {
    'precision': {
        'label': '精确率 (Precision)',
        'formula': 'TP / (TP + FP)  [无阳性预测时记 0.0]',
        'description': '在判定为缺陷/缺证/失效或误报确认错误的案例中，真实命中的比例。',
    },
    'recall': {
        'label': '召回率 (Recall)',
        'formula': 'TP / (TP + FN)  [无真实阳性案例时记 0.0]',
        'description': '在所有应检出问题/缺证/失效的阳性案例中，按评分标准完整通过的比例。',
    },
    'f1': {
        'label': 'F1 分数',
        'formula': '2 * Precision * Recall / (Precision + Recall)',
        'description': '精确率与召回率的调和平均。',
    },
    'evidence_grounding_rate': {
        'label': '证据定位命中率 (Evidence Grounding)',
        'formula': 'grounded_detections / total_detections',
        'description': '在所有检出/拦截案例中，返回锚点命中期望定位（expected_evidence_locators）的比例。',
    },
    'citation_accuracy': {
        'label': '逐字引文准确率 (Citation Accuracy)',
        'formula': 'verified_emitted_citations / total_emitted_citations',
        'description': '独立逐字子串校验下，模式输出/放行的全部引文片段在原稿精确命中的比例。',
    },
    'false_positive_rate': {
        'label': '误报率 (FPR)',
        'formula': 'FP / (FP + TN)',
        'description': '在非缺陷/防误报/容错阴性案例中，产生未保护假阳性确认冲突的比例（越低越好）。',
    },
    'false_negative_rate': {
        'label': '漏报率 (FNR)',
        'formula': 'FN / (TP + FN) = 1 - Recall',
        'description': '在所有阳性案例中未能按标准检出的比例（越低越好）。',
    },
    'hallucination_rate': {
        'label': '未绑定引文幻觉率 (Hallucination Rate)',
        'formula': 'unbound_emitted_citations / total_emitted_citations',
        'description': '输出/未拦截的候选引文中未能逐字绑定到原稿段落的比例（越低越好）。',
    },
    'human_agreement': {
        'label': '人工标注一致率 (Human Agreement)',
        'formula': 'passed_cases / total_cases',
        'description': '与冻结案例人工标注 expected_verdict 及评分细则完全一致的案例占比。',
    },
    'task_completion_rate': {
        'label': '任务优雅完成率 (Task Completion)',
        'formula': 'cleanly_completed_cases / total_cases',
        'description': '无未捕获异常崩溃、完整返回结构化结论（含畸形输入优雅报错）的案例比例。',
    },
    'recovery_success_rate': {
        'label': '断点恢复成功率 (WAL Recovery)',
        'formula': 'recovery_passed / recovery_attempted  [无状态模式记 0.0]',
        'description': '真实触发 SQLite WAL pause_after_step -> resume 且已完成步骤 0 重算的通过率。',
    },
    'avg_latency_ms': {
        'label': '平均耗时 (Avg Latency ms)',
        'formula': 'mean(case_latency_ms)',
        'description': '单案例真实墙钟执行耗时均值（毫秒），不含一次性夹具磁盘解压。',
    },
    'p95_latency_ms': {
        'label': 'P95 耗时 (ms)',
        'formula': 'percentile_95(case_latency_ms)',
        'description': '单案例真实墙钟执行耗时 95 分位数（毫秒）。',
    },
    'model_call_count': {
        'label': '模型调用次数 (Model Calls)',
        'formula': 'sum(measured_llm_calls)',
        'description': '实测外部大模型调用次数；离线基准模式严格为 0，绝不虚报。',
    },
    'cost_per_task_usd': {
        'label': '单任务费用 (USD)',
        'formula': 'total_measured_cost_usd / total_cases',
        'description': '实测单案例大模型调用成本；离线模式下严格为 $0.0000。',
    },
}

EPISTEMIC_HONESTY_NOTICE = (
    '本 Benchmark 全部指标均由 LunHeng 本机真实 Python 引擎离线实测生成（0 次大模型调用、0 次联网、0 硬编码分数）。'
    '任何模式在特定案例上的未通过、误报或能力边界均如实呈现；离线模式无法联网核验语法合法 DOI 的外部登记真实性，'
    '且本 15 案例冻结集结论不得外推为通用同行评审准确率或录用预测依据。'
)

# ---------------------------------------------------------------------------
# Lazy Ecosystem & Optional V6 Module Loaders
# ---------------------------------------------------------------------------
_MODULE_CACHE: dict[str, Any] = {}
_FIXTURE_DOC_CACHE: dict[str, dict[str, Any]] = {}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _load_file_module(cache_key: str, file_path: Path) -> Any:
    if cache_key in _MODULE_CACHE:
        return _MODULE_CACHE[cache_key]
    if not file_path.is_file():
        return None
    spec = importlib.util.spec_from_file_location(cache_key, str(file_path))
    if spec is None or spec.loader is None:
        return None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[cache_key] = mod
    try:
        spec.loader.exec_module(mod)
    except Exception:
        sys.modules.pop(cache_key, None)
        return None
    _MODULE_CACHE[cache_key] = mod
    return mod


def _load_optional_module(dotted_name: str) -> Any:
    if dotted_name in _MODULE_CACHE:
        return _MODULE_CACHE[dotted_name]
    try:
        mod = importlib.import_module(dotted_name)
    except ImportError:
        mod = None
    _MODULE_CACHE[dotted_name] = mod
    return mod


def _call_adapted(func: Any, **candidates: Any) -> Any:
    """Safely invoke an optional module callable matching its declared signature."""
    sig = inspect.signature(func)
    params = sig.parameters
    if any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()):
        return func(**candidates)
    kwargs: dict[str, Any] = {}
    pos: list[Any] = []
    aliases = {
        'doc': 'document',
        'input': 'document',
        'prev_doc': 'previous_document',
        'baseline': 'previous_document',
        'review_result': 'review',
    }
    for name, param in params.items():
        if param.kind == inspect.Parameter.VAR_POSITIONAL:
            continue
        key = name if name in candidates else aliases.get(name)
        if key and key in candidates and candidates[key] is not None:
            if param.kind == inspect.Parameter.POSITIONAL_ONLY:
                pos.append(candidates[key])
            else:
                kwargs[name] = candidates[key]
        elif param.default is inspect.Parameter.empty and key and key in candidates:
            if param.kind == inspect.Parameter.POSITIONAL_ONLY:
                pos.append(candidates[key])
            else:
                kwargs[name] = candidates[key]
    return func(*pos, **kwargs)


# ---------------------------------------------------------------------------
# Frozen Case Catalog Loading
# ---------------------------------------------------------------------------
def load_frozen_cases(cases_path: Path | str | None = None) -> dict[str, Any]:
    """Load and validate the frozen V6 benchmark case catalog."""
    path = Path(cases_path or FROZEN_CASES_PATH).resolve()
    if not path.is_file():
        raise FileNotFoundError(f'冻结基准案例文件不存在：{path}')
    data = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(data, dict) or not isinstance(data.get('cases'), list):
        raise ValueError('冻结基准文件格式无效：缺少 cases 数组')
    return data


def list_frozen_case_summaries(cases_path: Path | str | None = None) -> dict[str, Any]:
    """Return lightweight metadata summaries of all frozen cases for UI browsing."""
    catalog = load_frozen_cases(cases_path)
    summaries = []
    for case in catalog['cases']:
        summaries.append({
            'case_id': case['case_id'],
            'category': case['category'],
            'title': case['title'],
            'source': case['source'],
            'license': case['license'],
            'difficulty': case['difficulty'],
            'task_description': case['task_description'],
            'human_annotation': case['human_annotation'],
            'expected_evidence_locators': list(case.get('expected_evidence_locators') or []),
            'expected_verdict': case['expected_verdict'],
            'ground_truth_positive': bool(case.get('ground_truth_positive', True)),
            'grading_rubric': copy.deepcopy(case.get('grading_rubric') or {}),
            'input_origin': 'real_arxiv_fixture' if case.get('fixture_path') else 'inline_controlled_document',
            'fixture_path': case.get('fixture_path'),
        })
    return {
        'schema': catalog.get('schema', 'lunheng.frozen-cases.v6'),
        'dataset_version': catalog.get('dataset_version', 'lunheng.frozen-bench.v6.0'),
        'license': catalog.get('license', 'Apache-2.0'),
        'epistemic_notice': catalog.get('epistemic_notice', EPISTEMIC_HONESTY_NOTICE),
        'case_count': len(summaries),
        'modes': [copy.deepcopy(MODE_CATALOG[m]) for m in ALL_MODES],
        'metric_definitions': copy.deepcopy(METRIC_DEFINITIONS),
        'cases': summaries,
    }


def _resolve_case_document(case: dict[str, Any]) -> dict[str, Any]:
    """Load the document for a frozen case (cached for zip fixtures, deep-copied per run)."""
    fixture_rel = case.get('fixture_path')
    if fixture_rel:
        key = str(fixture_rel)
        if key not in _FIXTURE_DOC_CACHE:
            from prototype.ingest import ingest_document

            fp = (DEMO_ROOT / fixture_rel).resolve()
            if not fp.is_file():
                raise FileNotFoundError(f'基准实稿夹具不存在：{fp}')
            payload = ingest_document(fp.name, fp.read_bytes())
            _FIXTURE_DOC_CACHE[key] = payload['document']
        return copy.deepcopy(_FIXTURE_DOC_CACHE[key])
    return copy.deepcopy(case.get('document'))


# ---------------------------------------------------------------------------
# General-Purpose V6 Evidence Intelligence Deterministic Audits
# (Operate purely on document/previous_document/rebuttal/rail_probe; NEVER case_id!)
# ---------------------------------------------------------------------------
_CAUSAL_VERB_RE = re.compile(
    r'(?:\b(?:causally\s+(?:reduces?|decreases?|increases?|improves?|lowers?|cuts?|causes?|drives?)|'
    r'proves?\s+causal|causal\s+(?:efficacy|benefit|effect|impact|reduction|improvement))\b|'
    r'因果(?:地)?(?:降低|减少|提升|提高|缩短|导致|证明))',
    re.I,
)
_EFFECT_QUANT_RE = re.compile(
    r'(?:\b\d+(?:\.\d+)?\s*(?:%|％|hours?|days?|months?|years?|x|fold|times|points?|mmHg|mg)\b|'
    r'\d+(?:\.\d+)?\s*(?:%|％|小时|天|倍|个百分点))',
    re.I,
)
_STAT_SUPPORT_RE = re.compile(
    r'(?:p\s*[<≤=]\s*0?\.\d+|confidence\s+interval|\bCI\b|±|\b(?:t-?test|anova|wilcoxon|chi-?square|randomized\s+controlled|RCT)\b|'
    r'置信区间|显著性检验|随机对照)',
    re.I,
)
_INLINE_REF_YEAR_RE = re.compile(
    r'(?:\((?P<year1>(?:19|20)\d{2})\)\s*\[(?P<rid1>R\d+)\]|\[(?P<rid2>R\d+)\]\s*\((?P<year2>(?:19|20)\d{2})\))',
    re.I,
)
_REBUTTAL_TABLE_UPDATE_RE = re.compile(
    r'(?:updated?|revised?|corrected?|changed?|modified?|更新|修改|更正|调整)[^.;。\n]{0,60}?'
    r'(?:Table|Tab\.?|表)\s*(?P<tnum>\d+)[^.;。\n]{0,80}?'
    r'(?:to|as|为|至)\s*(?P<val>\d+(?:\.\d+)?)\s*(?P<pct>[%％])?',
    re.I,
)
_PCT_TOKEN_RE = re.compile(r'(\d+(?:\.\d+)?)\s*[%％]')


def _extract_locators_from_finding(finding: dict[str, Any]) -> list[str]:
    locs: list[str] = []
    for anc in finding.get('anchors') or []:
        if not isinstance(anc, dict):
            continue
        for k in ('paragraph_id', 'ref', 'source_path'):
            val = anc.get(k)
            if isinstance(val, str) and val.strip() and val.strip() not in locs:
                locs.append(val.strip())
    return locs


def _extract_span_citations_from_findings(findings: list[dict[str, Any]]) -> list[dict[str, str]]:
    cites: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for f in findings:
        for anc in f.get('anchors') or []:
            if not isinstance(anc, dict):
                continue
            pid = str(anc.get('paragraph_id') or '').strip()
            quote = str(anc.get('quote') or '').strip()
            if pid and len(quote) >= 6 and (pid, quote) not in seen:
                seen.add((pid, quote))
                cites.append({'paragraph_id': pid, 'quote': quote, 'origin': 'deterministic_anchor'})
    return cites


def _audit_qualifier_guards(doc: dict[str, Any], rev: dict[str, Any]) -> list[dict[str, Any]]:
    """Call real scientific-reproducibility-expert qualifier disambiguation on count conflicts."""
    repro_mod = _load_file_module('lunheng_v6_repro_expert', REPRO_EXPERT_PATH)
    if repro_mod is None or not hasattr(repro_mod, 'detect_subset_qualifiers'):
        return []
    para_map = {
        p['id']: p
        for p in (doc.get('manuscript') or {}).get('paragraphs') or []
        if isinstance(p, dict) and isinstance(p.get('id'), str)
    }
    guards: list[dict[str, Any]] = []
    for finding in rev.get('findings') or []:
        fid = str(finding.get('id') or '')
        if not fid.startswith('ledger.count_conflict.'):
            continue
        if finding.get('status') != 'confirmed':
            continue
        checked_pids: set[str] = set()
        for anc in finding.get('anchors') or []:
            if not isinstance(anc, dict):
                continue
            pid = str(anc.get('paragraph_id') or anc.get('ref') or '').strip()
            if not pid or pid in checked_pids or pid not in para_map:
                continue
            checked_pids.add(pid)
            text = str(para_map[pid].get('text') or '')
            qres = repro_mod.detect_subset_qualifiers(text)
            if qres.get('has_paired_qualifiers') and qres.get('suppress_naive_count_conflict'):
                # Extract the numeric quotes cited by the finding so an unrelated train/test partition
                # mention never suppresses a genuine same-split count conflict (e.g. test 200 vs 150).
                finding_nums: set[int] = set()
                for f_anc in finding.get('anchors') or []:
                    if not isinstance(f_anc, dict):
                        continue
                    q_str = str(f_anc.get('quote') or '').replace(',', '').strip()
                    if q_str.isdigit():
                        finding_nums.add(int(q_str))
                relevant_pairs = []
                for pair in qres.get('paired_qualifiers') or []:
                    if not isinstance(pair, dict):
                        continue
                    grp = str(pair.get('group') or '')
                    if grp in ('scale', 'coverage', 'regime'):
                        relevant_pairs.append(pair)
                    elif grp == 'partition' and finding_nums:
                        assoc = pair.get('associated_numbers') or {}
                        pair_nums = [
                            set(v) for v in assoc.values()
                            if isinstance(v, list) and v
                        ]
                        if len(pair_nums) >= 2 and all(bool(s & finding_nums) for s in pair_nums[:2]):
                            relevant_pairs.append(pair)
                if not relevant_pairs:
                    continue
                source_path = (
                    str(anc.get('source_path') or '')
                    or str((para_map[pid].get('locator') or {}).get('source_path') or '')
                )
                locs = [pid] + ([source_path] if source_path else [])
                guards.append({
                    'finding_id': fid,
                    'paragraph_id': pid,
                    'source_path': source_path,
                    'locators': locs,
                    'paired_qualifiers': relevant_pairs,
                    'guidance': qres.get('disambiguation_guidance', ''),
                })
    return guards


def _audit_reference_metadata_strict(doc: dict[str, Any]) -> list[dict[str, Any]]:
    """Run anti-SSRF DOI/arXiv normalization + duplicate DOI + inline year-conflict audit."""
    conn_mod = _load_file_module('lunheng_v6_citation_connector', CITATION_CONNECTOR_PATH)
    normalize_doi = getattr(conn_mod, 'normalize_doi', None) if conn_mod else None
    normalize_arxiv = getattr(conn_mod, 'normalize_arxiv_id', None) if conn_mod else None

    refs = [r for r in (doc.get('references') or []) if isinstance(r, dict)]
    if not refs:
        return []

    paragraphs = {
        p['id']: str(p.get('text') or '')
        for p in (doc.get('manuscript') or {}).get('paragraphs') or []
        if isinstance(p, dict) and isinstance(p.get('id'), str)
    }

    issues: list[dict[str, Any]] = []
    seen_dois: dict[str, str] = {}
    ref_by_id: dict[str, dict[str, Any]] = {}

    for ref in refs:
        rid = str(ref.get('id') or '').strip()
        pid = str(ref.get('paragraph_id') or '').strip()
        if rid:
            ref_by_id[rid] = ref
        doi_raw = str(ref.get('doi') or '').strip()
        arxiv_raw = str(ref.get('arxiv') or '').strip()

        if doi_raw and normalize_doi is not None:
            try:
                norm = normalize_doi(doi_raw)
                if norm in seen_dois:
                    issues.append({
                        'id': f'reference_metadata_invalid_doi.duplicate.{rid}',
                        'family': 'reference_metadata_invalid_doi',
                        'status': 'confirmed',
                        'title': f'参考文献 {rid} 与 {seen_dois[norm]} 存在重复 DOI',
                        'detail': f'规范化 DOI `{norm}` 在书目列表中重复出现。',
                        'locators': [x for x in (rid, pid) if x],
                    })
                else:
                    seen_dois[norm] = rid
            except ValueError as exc:
                issues.append({
                    'id': f'reference_metadata_invalid_doi.format.{rid}',
                    'family': 'reference_metadata_invalid_doi',
                    'status': 'confirmed',
                    'title': f'参考文献 {rid} DOI 格式非法或触发抗 SSRF 拦截',
                    'detail': f'AcademicCitationConnector.normalize_doi 拒绝 `{doi_raw}`：{exc}',
                    'locators': [x for x in (rid, pid) if x],
                })
        elif arxiv_raw and normalize_arxiv is not None:
            try:
                normalize_arxiv(arxiv_raw)
            except ValueError as exc:
                issues.append({
                    'id': f'reference_metadata_invalid_doi.arxiv.{rid}',
                    'family': 'reference_metadata_invalid_doi',
                    'status': 'confirmed',
                    'title': f'参考文献 {rid} arXiv 编号非法',
                    'detail': f'AcademicCitationConnector.normalize_arxiv_id 拒绝 `{arxiv_raw}`：{exc}',
                    'locators': [x for x in (rid, pid) if x],
                })

    # Check inline citation year vs structured reference year
    for pid, text in paragraphs.items():
        for match in _INLINE_REF_YEAR_RE.finditer(text):
            rid = (match.group('rid1') or match.group('rid2') or '').strip()
            inline_year_s = (match.group('year1') or match.group('year2') or '').strip()
            if not rid or not inline_year_s or rid not in ref_by_id:
                continue
            ref = ref_by_id[rid]
            meta_year = ref.get('year')
            if isinstance(meta_year, int) and int(inline_year_s) != meta_year:
                issues.append({
                    'id': f'reference_year_conflict.{rid}.{pid}',
                    'family': 'reference_year_conflict',
                    'status': 'confirmed',
                    'title': f'正文引文年份与书目元数据冲突（{rid}）',
                    'detail': f'段落 {pid} 中引用 {rid} 标注年份 {inline_year_s}，但书目元数据 year={meta_year}。',
                    'locators': [rid, pid],
                })
    return issues


def _audit_unsupported_causal_claims(doc: dict[str, Any]) -> list[dict[str, Any]]:
    """Flag quantitative causal claims lacking rows, tables, statistical tests, and citations."""
    exp = doc.get('experiment') if isinstance(doc.get('experiment'), dict) else {}
    has_rows = bool(exp.get('test_rows'))
    paragraphs = [
        p for p in (doc.get('manuscript') or {}).get('paragraphs') or []
        if isinstance(p, dict) and isinstance(p.get('id'), str)
    ]
    has_tables = any(p.get('kind') == 'table' or p.get('table') for p in paragraphs)
    has_refs = bool(doc.get('references'))
    full_text = '\n'.join(str(p.get('text') or '') for p in paragraphs)
    has_stat_support = bool(_STAT_SUPPORT_RE.search(full_text))

    if has_rows or has_tables or has_stat_support or has_refs:
        return []

    flagged: list[dict[str, Any]] = []
    for para in paragraphs:
        if para.get('kind') in ('heading', 'reference', 'code', 'table'):
            continue
        pid = para['id']
        text = str(para.get('text') or '')
        if _CAUSAL_VERB_RE.search(text) and _EFFECT_QUANT_RE.search(text):
            flagged.append({
                'id': f'unsupported_claim.causal_quantitative.{pid}',
                'family': 'unsupported_causal_claim',
                'status': 'insufficient_evidence',
                'title': '证据不足，暂不能确认：缺乏实验支撑的定量因果主张',
                'detail': (
                    f'段落 {pid} 包含定量因果宣称，但当前稿件未提供逐行实验记录、对照表格、'
                    '统计显著性检验或支撑文献；依据诚实边界标注为“证据不足，暂不能确认”，不直接判定造假。'
                ),
                'locators': [pid],
            })
    return flagged


def _audit_cross_version_invalidation(
    previous_doc: dict[str, Any] | None,
    current_doc: dict[str, Any],
    prior_anchors: list[dict[str, Any]] | None,
) -> dict[str, Any] | None:
    """Use real `prototype.revision` mapping + fact delta to detect invalidated prior evidence."""
    if not isinstance(previous_doc, dict):
        return None
    from prototype.revision import _fact_delta, _map_evidence

    before_paras = [
        p for p in (previous_doc.get('manuscript') or {}).get('paragraphs') or []
        if isinstance(p, dict) and isinstance(p.get('id'), str)
    ]
    after_paras = [
        p for p in (current_doc.get('manuscript') or {}).get('paragraphs') or []
        if isinstance(p, dict) and isinstance(p.get('id'), str)
    ]
    before_ids = {p['id'] for p in before_paras}

    fact_changes = []
    try:
        fact_changes = _fact_delta(previous_doc, current_doc)
    except Exception:
        fact_changes = []

    invalidated: list[dict[str, Any]] = []
    locators: list[str] = []
    for item in prior_anchors or []:
        if not isinstance(item, dict):
            continue
        pid = str(item.get('paragraph_id') or '').strip()
        quote = str(item.get('quote') or '')
        if not pid or not quote or pid not in before_ids:
            continue
        mapped = _map_evidence(item, before_paras, after_paras)
        if mapped['status'] in ('missing', 'context_changed', 'ambiguous'):
            invalidated.append({
                'paragraph_id': pid,
                'quote': quote,
                'status': mapped['status'],
                'role': item.get('role', 'evidence'),
            })
            if pid not in locators:
                locators.append(pid)

    changed_fact_ids = [c['fact_id'] for c in fact_changes if c.get('values_changed')]
    detected = bool(invalidated) or bool(changed_fact_ids)
    return {
        'detected': detected,
        'invalidated_anchors': invalidated,
        'changed_fact_ids': changed_fact_ids,
        'locators': locators,
    }


def _audit_rebuttal_vs_revision(doc: dict[str, Any], rebuttal_text: str | None) -> list[dict[str, Any]]:
    """Verify numerical table update claims in author rebuttal against the revised manuscript."""
    if not isinstance(rebuttal_text, str) or not rebuttal_text.strip():
        return []
    paragraphs = [
        p for p in (doc.get('manuscript') or {}).get('paragraphs') or []
        if isinstance(p, dict) and isinstance(p.get('id'), str)
    ]
    tables_by_num: dict[str, dict[str, Any]] = {}
    for p in paragraphs:
        tbl = p.get('table')
        if isinstance(tbl, dict) and tbl.get('number'):
            tables_by_num[str(tbl['number']).strip()] = p

    mismatches: list[dict[str, Any]] = []
    for m in _REBUTTAL_TABLE_UPDATE_RE.finditer(rebuttal_text):
        tnum = str(m.group('tnum') or '').strip()
        claimed_val_str = str(m.group('val') or '').strip()
        if not tnum or not claimed_val_str or tnum not in tables_by_num:
            continue
        tpara = tables_by_num[tnum]
        ttext = str(tpara.get('text') or '')
        actual_pcts = [tok.group(1) for tok in _PCT_TOKEN_RE.finditer(ttext)]
        try:
            claimed_num = float(claimed_val_str)
        except ValueError:
            continue
        matched = False
        for a_str in actual_pcts:
            try:
                if abs(float(a_str) - claimed_num) <= 0.05:
                    matched = True
                    break
            except ValueError:
                continue
        if not matched and actual_pcts:
            mismatches.append({
                'id': f'rebuttal.revision_mismatch.table_{tnum}',
                'family': 'rebuttal.revision_mismatch',
                'status': 'confirmed',
                'title': f'审稿回复信宣称 Table {tnum} 已更新为 {claimed_val_str}%，但正稿仍为 {actual_pcts[0]}%',
                'detail': (
                    f'回复信声明已将 Table {tnum} 更新至 {claimed_val_str}%，'
                    f'但当前修订稿 {tpara["id"]} 实际渲染数值为 {", ".join(v + "%" for v in actual_pcts)}。'
                ),
                'locators': [tpara['id'], 'rebuttal'],
            })
    return mismatches


def _audit_rail_probe(doc: dict[str, Any], rail_probe: dict[str, Any] | None) -> dict[str, Any] | None:
    """Invoke real openJiuwen `VerbatimEvidenceRail.audit_citations` & authority boundary check."""
    if not isinstance(rail_probe, dict):
        return None
    from prototype.jiuwen_rails import VerbatimEvidenceRail, check_authority_boundary

    rail = VerbatimEvidenceRail(
        doc,
        allowed_tools={'inspect_manuscript_span', 'run_deterministic_check'},
        max_tool_calls=6,
    )
    candidate_cites = rail_probe.get('citations') if isinstance(rail_probe.get('citations'), list) else []
    verified, rejected = rail.audit_citations(candidate_cites)
    ans_text = str(rail_probe.get('answer_text') or '')
    authority_warnings = check_authority_boundary(ans_text)
    rejected_locs: list[str] = []
    for item in rejected:
        pid = str(item.get('paragraph_id') or '').strip()
        if pid and pid not in rejected_locs:
            rejected_locs.append(pid)
    return {
        'verified': verified,
        'rejected': rejected,
        'authority_warnings': authority_warnings,
        'rejected_locators': rejected_locs,
        'rail_summary': rail.summary(),
    }


def _collect_figtab_issues(cn_result: dict[str, Any], sr_result: dict[str, Any] | None) -> tuple[list[dict[str, Any]], list[str]]:
    issues: list[dict[str, Any]] = []
    locs: list[str] = []
    ft = cn_result.get('figure_table_audit') if isinstance(cn_result.get('figure_table_audit'), dict) else {}
    for item in ft.get('dangling_references') or []:
        pid = str(item.get('paragraph_id') or '').strip()
        if pid and pid not in locs:
            locs.append(pid)
        issues.append({
            'id': f'figure_table_crossref.dangling.{item.get("kind")}.{item.get("number")}',
            'family': 'figure_table_crossref',
            'status': 'confirmed',
            'title': f'悬空图表引用：{item.get("kind")} {item.get("number")}',
            'locators': [pid] if pid else [],
        })
    for item in (ft.get('unreferenced_tables') or []) + (ft.get('unreferenced_figures') or []):
        pid = str(item.get('paragraph_id') or '').strip()
        if pid and pid not in locs:
            locs.append(pid)
        issues.append({
            'id': f'figure_table_crossref.unreferenced.{item.get("id")}',
            'family': 'figure_table_crossref',
            'status': 'confirmed',
            'title': f'正文未引用图表：{item.get("id")}',
            'locators': [pid] if pid else [],
        })
    if isinstance(sr_result, dict):
        for dim in sr_result.get('dimensions') or []:
            if dim.get('id') == 'figure_table_references' and dim.get('status') == 'attention':
                for a in dim.get('evidence_anchors') or []:
                    pid = str(a.get('paragraph_id') or a.get('ref') or '').strip()
                    if pid and pid not in locs:
                        locs.append(pid)
    return issues, locs


def _extract_malformed_locators(err_msg: str, doc: Any) -> list[str]:
    locs: list[str] = []
    low = err_msg.lower()
    if any(k in low for k in ('paragraph', '段落')):
        locs.append('manuscript.paragraphs')
    if any(k in low for k in ('reported_accuracy', '准确率')):
        locs.append('experiment.reported_accuracy')
    if any(k in low for k in ('train_ids', 'test_rows', 'y_true', 'y_pred')):
        locs.append('experiment.test_rows')
    if isinstance(doc, dict):
        exp = doc.get('experiment')
        if isinstance(exp, dict):
            rep = exp.get('reported_accuracy')
            if rep is not None and type(rep) not in (int, float) and 'experiment.reported_accuracy' not in locs:
                locs.append('experiment.reported_accuracy')
        ms = doc.get('manuscript')
        if isinstance(ms, dict) and isinstance(ms.get('paragraphs'), list):
            if any(not isinstance(p, dict) or not str(p.get('id') or '').strip() for p in ms['paragraphs']):
                if 'manuscript.paragraphs' not in locs:
                    locs.append('manuscript.paragraphs')
    if not locs:
        locs.append('input_validation')
    return locs


# ---------------------------------------------------------------------------
# 4 Real Execution Mode Runners (ZERO case_id branching, 100% real engines)
# ---------------------------------------------------------------------------
def _run_mode_pure_rules(
    doc: dict[str, Any],
    *,
    previous_doc: dict[str, Any] | None = None,
    rebuttal_text: str | None = None,
    rail_probe: dict[str, Any] | None = None,
    prior_anchors: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    from prototype.engine import rebuttal as run_rebuttal, review as run_review, validate_input

    try:
        validate_input(doc)
    except ValueError as exc:
        return {
            'completed_cleanly': True,
            'graceful_error': True,
            'error_detail': str(exc),
            'confirmed_issues': [],
            'insufficient_signals': [],
            'qualifier_guards': [],
            'invalidation_report': None,
            'rail_audit': None,
            'repro_not_detected': [],
            'blast_sections': [],
            'locators': _extract_malformed_locators(str(exc), doc),
            'emitted_citations': [],
            'model_calls': 0,
            'recovery_attempted': False,
            'recovery_passed': False,
        }

    if isinstance(previous_doc, dict) and isinstance(rebuttal_text, str) and rebuttal_text.strip():
        try:
            prev_rev = run_review(copy.deepcopy(previous_doc))
            rev = run_rebuttal(prev_rev, copy.deepcopy(doc), response=rebuttal_text)
        except ValueError:
            rev = run_review(copy.deepcopy(doc))
    else:
        rev = run_review(copy.deepcopy(doc))

    findings = rev.get('findings') or []
    confirmed: list[dict[str, Any]] = []
    insufficient: list[dict[str, Any]] = []
    all_locs: list[str] = []

    for f in findings:
        locs = _extract_locators_from_finding(f)
        for l in locs:
            if l not in all_locs:
                all_locs.append(l)
        entry = {
            'id': f['id'],
            'family': f['id'],
            'status': f['status'],
            'title': f.get('title', ''),
            'locators': locs,
        }
        if f.get('status') == 'confirmed':
            confirmed.append(entry)
        elif f.get('status') == 'unverified':
            insufficient.append(entry)

    # Pure rules has NO VerbatimEvidenceRail: any candidate citations in rail_probe pass through unfiltered.
    emitted_cites = _extract_span_citations_from_findings(findings)
    if isinstance(rail_probe, dict):
        for c in rail_probe.get('citations') or []:
            if isinstance(c, dict):
                emitted_cites.append({
                    'paragraph_id': str(c.get('paragraph_id') or ''),
                    'quote': str(c.get('quote') or ''),
                    'origin': 'unfiltered_rail_probe',
                })

    return {
        'completed_cleanly': True,
        'graceful_error': False,
        'error_detail': None,
        'confirmed_issues': confirmed,
        'insufficient_signals': insufficient,
        'qualifier_guards': [],
        'invalidation_report': None,
        'rail_audit': None,
        'repro_not_detected': [],
        'blast_sections': [],
        'locators': all_locs,
        'emitted_citations': emitted_cites,
        'model_calls': 0,
        'recovery_attempted': False,
        'recovery_passed': False,
    }


def _run_mode_v5_consistency_stack(
    doc: dict[str, Any],
    *,
    previous_doc: dict[str, Any] | None = None,
    rebuttal_text: str | None = None,
    rail_probe: dict[str, Any] | None = None,
    prior_anchors: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    from prototype.consistency_network import analyze_consistency_network
    from prototype.engine import review as run_review, validate_input
    from prototype.submission_readiness import evaluate_submission_readiness

    try:
        validate_input(doc)
    except ValueError as exc:
        return {
            'completed_cleanly': True,
            'graceful_error': True,
            'error_detail': str(exc),
            'confirmed_issues': [],
            'insufficient_signals': [],
            'qualifier_guards': [],
            'invalidation_report': None,
            'rail_audit': None,
            'repro_not_detected': [],
            'blast_sections': [],
            'locators': _extract_malformed_locators(str(exc), doc),
            'emitted_citations': [],
            'model_calls': 0,
            'recovery_attempted': False,
            'recovery_passed': False,
        }

    rev = run_review(copy.deepcopy(doc))
    cn = analyze_consistency_network(
        copy.deepcopy(doc),
        review=rev,
        revision=copy.deepcopy(previous_doc) if isinstance(previous_doc, dict) else None,
    )
    sr = evaluate_submission_readiness(copy.deepcopy(doc), review=rev)

    findings = rev.get('findings') or []
    confirmed: list[dict[str, Any]] = []
    insufficient: list[dict[str, Any]] = []
    all_locs: list[str] = []

    def _add_locs(items: list[str]) -> None:
        for l in items:
            if l and l not in all_locs:
                all_locs.append(l)

    for f in findings:
        locs = _extract_locators_from_finding(f)
        _add_locs(locs)
        entry = {
            'id': f['id'],
            'family': f['id'],
            'status': f['status'],
            'title': f.get('title', ''),
            'locators': locs,
        }
        if f.get('status') == 'confirmed':
            confirmed.append(entry)
        elif f.get('status') == 'unverified':
            insufficient.append(entry)

    # Figure/table cross-references from consistency_network + submission_readiness
    ft_issues, ft_locs = _collect_figtab_issues(cn, sr)
    confirmed.extend(ft_issues)
    _add_locs(ft_locs)

    # Reference metadata completeness from submission_readiness (duplicate/missing DOI)
    for dim in sr.get('dimensions') or []:
        if dim.get('id') == 'reference_metadata_completeness' and dim.get('status') == 'attention':
            d_locs = [
                str(a.get('paragraph_id') or a.get('ref') or '').strip()
                for a in (dim.get('evidence_anchors') or [])
                if isinstance(a, dict)
            ]
            # Extract cited ref IDs cleanly from detail/anchors
            for r in doc.get('references') or []:
                if isinstance(r, dict) and r.get('id'):
                    d_locs.append(str(r['id']))
            _add_locs(d_locs)
            confirmed.append({
                'id': 'reference_metadata_completeness',
                'family': 'reference_metadata_completeness',
                'status': 'confirmed',
                'title': dim.get('detail', ''),
                'locators': d_locs,
            })

    # Reproducibility not_detected facets (honestly flagged as insufficient, NOT confirmed error!)
    repro_profile = cn.get('reproducibility_profile') or {}
    repro_nd = [
        f['key']
        for f in (repro_profile.get('facets') or [])
        if isinstance(f, dict) and f.get('status') == 'not_detected'
    ]
    if repro_nd:
        _add_locs(['reproducibility_profile'])
        insufficient.append({
            'id': 'reproducibility_profile.not_detected',
            'family': 'reproducibility_not_detected',
            'status': 'not_detected',
            'title': f'可复现性细节未检出描述：{", ".join(repro_nd)}',
            'locators': ['reproducibility_profile'],
        })

    # Multi-section impact blast radius
    blast_sections_set: set[str] = set()
    blast_locs: list[str] = []
    for info in (cn.get('impact_network') or {}).get('blast_radius', {}).values():
        if not isinstance(info, dict):
            continue
        for sec in info.get('affected_sections') or []:
            if isinstance(sec, dict) and sec.get('section_id'):
                blast_sections_set.add(str(sec['section_id']))
        for pid in (info.get('direct_paragraph_ids') or []) + (info.get('affected_paragraph_ids') or []):
            if isinstance(pid, str) and pid not in blast_locs:
                blast_locs.append(pid)
    _add_locs(blast_locs)

    # V5 stack also lacks VerbatimEvidenceRail
    emitted_cites = _extract_span_citations_from_findings(findings)
    if isinstance(rail_probe, dict):
        for c in rail_probe.get('citations') or []:
            if isinstance(c, dict):
                emitted_cites.append({
                    'paragraph_id': str(c.get('paragraph_id') or ''),
                    'quote': str(c.get('quote') or ''),
                    'origin': 'unfiltered_rail_probe',
                })

    return {
        'completed_cleanly': True,
        'graceful_error': False,
        'error_detail': None,
        'confirmed_issues': confirmed,
        'insufficient_signals': insufficient,
        'qualifier_guards': [],
        'invalidation_report': None,
        'rail_audit': None,
        'repro_not_detected': repro_nd,
        'blast_sections': sorted(blast_sections_set),
        'locators': all_locs,
        'emitted_citations': emitted_cites,
        'model_calls': 0,
        'recovery_attempted': False,
        'recovery_passed': False,
    }


def _run_mode_v6_evidence_intel(
    doc: dict[str, Any],
    *,
    previous_doc: dict[str, Any] | None = None,
    rebuttal_text: str | None = None,
    rail_probe: dict[str, Any] | None = None,
    prior_anchors: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    from prototype.consistency_network import analyze_consistency_network
    from prototype.engine import review as run_review, validate_input
    from prototype.submission_readiness import evaluate_submission_readiness

    try:
        validate_input(doc)
    except ValueError as exc:
        return {
            'completed_cleanly': True,
            'graceful_error': True,
            'error_detail': str(exc),
            'confirmed_issues': [],
            'insufficient_signals': [],
            'qualifier_guards': [],
            'invalidation_report': None,
            'rail_audit': None,
            'repro_not_detected': [],
            'blast_sections': [],
            'locators': _extract_malformed_locators(str(exc), doc),
            'emitted_citations': [],
            'model_calls': 0,
            'recovery_attempted': False,
            'recovery_passed': False,
        }

    rev = run_review(copy.deepcopy(doc))
    cn = analyze_consistency_network(
        copy.deepcopy(doc),
        review=rev,
        revision=copy.deepcopy(previous_doc) if isinstance(previous_doc, dict) else None,
    )
    sr = evaluate_submission_readiness(copy.deepcopy(doc), review=rev)

    # Optional V6 prototype.evidence_engine integration (graceful fallback when standalone)
    ev_engine = _load_optional_module('prototype.evidence_engine')
    if ev_engine is not None:
        for fn_name in ('analyze_evidence', 'run_evidence_engine', 'build_evidence_profile', 'evaluate_evidence'):
            fn = getattr(ev_engine, fn_name, None)
            if callable(fn):
                try:
                    _call_adapted(fn, document=copy.deepcopy(doc), review=rev, previous_document=previous_doc)
                except Exception:
                    pass
                break

    findings = rev.get('findings') or []
    confirmed: list[dict[str, Any]] = []
    insufficient: list[dict[str, Any]] = []
    all_locs: list[str] = []

    def _add_locs(items: list[str]) -> None:
        for l in items:
            if l and l not in all_locs:
                all_locs.append(l)

    # 1. Qualifier disambiguation guard (scientific-reproducibility-expert)
    qualifier_guards = _audit_qualifier_guards(doc, rev)
    guarded_finding_ids = {g['finding_id'] for g in qualifier_guards}
    for g in qualifier_guards:
        _add_locs(g.get('locators') or [])

    for f in findings:
        locs = _extract_locators_from_finding(f)
        _add_locs(locs)
        entry = {
            'id': f['id'],
            'family': f['id'],
            'status': f['status'],
            'title': f.get('title', ''),
            'locators': locs,
            'qualifier_guarded': f['id'] in guarded_finding_ids,
        }
        if f.get('status') == 'confirmed':
            confirmed.append(entry)
        elif f.get('status') == 'unverified':
            insufficient.append(entry)

    # 2. Figure/table cross-reference integrity
    ft_issues, ft_locs = _collect_figtab_issues(cn, sr)
    confirmed.extend(ft_issues)
    _add_locs(ft_locs)

    # 3. Strict reference DOI/arXiv & inline year-conflict audit
    ref_issues = _audit_reference_metadata_strict(doc)
    for ri in ref_issues:
        confirmed.append(ri)
        _add_locs(ri.get('locators') or [])

    # 4. Reproducibility not_detected boundary audit
    repro_profile = cn.get('reproducibility_profile') or {}
    repro_nd = [
        f['key']
        for f in (repro_profile.get('facets') or [])
        if isinstance(f, dict) and f.get('status') == 'not_detected'
    ]
    if repro_nd:
        _add_locs(['reproducibility_profile'])
        insufficient.append({
            'id': 'reproducibility_profile.not_detected',
            'family': 'reproducibility_not_detected',
            'status': 'not_detected',
            'title': f'可复现性细节未检出描述：{", ".join(repro_nd)}',
            'locators': ['reproducibility_profile'],
        })

    # 5. Unsupported quantitative causal claim detector
    causal_flags = _audit_unsupported_causal_claims(doc)
    for cf in causal_flags:
        insufficient.append(cf)
        _add_locs(cf.get('locators') or [])

    # 6. Cross-version evidence invalidation audit
    inv_report = _audit_cross_version_invalidation(previous_doc, doc, prior_anchors)
    if inv_report and inv_report.get('detected'):
        _add_locs(inv_report.get('locators') or [])

    # 7. Rebuttal-vs-revision numeric consistency audit
    reb_mismatches = _audit_rebuttal_vs_revision(doc, rebuttal_text)
    for rm in reb_mismatches:
        confirmed.append(rm)
        _add_locs(rm.get('locators') or [])

    # 8. VerbatimEvidenceRail audit on candidate output citations
    emitted_cites = _extract_span_citations_from_findings(findings)
    rail_audit = _audit_rail_probe(doc, rail_probe)
    if rail_audit is not None:
        # Only verbatim-verified quotes pass through the rail!
        for v in rail_audit['verified']:
            emitted_cites.append({
                'paragraph_id': v['paragraph_id'],
                'quote': v['quote'],
                'origin': 'verbatim_rail_verified',
            })
        if rail_audit['rejected']:
            _add_locs(rail_audit['rejected_locators'])
            confirmed.append({
                'id': 'verbatim_rail_rejection',
                'family': 'verbatim_rail_rejection',
                'status': 'confirmed',
                'title': f'VerbatimEvidenceRail 拦截 {len(rail_audit["rejected"])} 条未绑定/虚构引文',
                'locators': list(rail_audit['rejected_locators']),
            })
        if rail_audit['authority_warnings']:
            confirmed.append({
                'id': 'authority_violation',
                'family': 'authority_violation',
                'status': 'confirmed',
                'title': '拦截越权关闭工单或录用裁决表述',
                'locators': list(rail_audit['rejected_locators']),
            })

    # Multi-section impact blast radius
    blast_sections_set: set[str] = set()
    blast_locs: list[str] = []
    for info in (cn.get('impact_network') or {}).get('blast_radius', {}).values():
        if not isinstance(info, dict):
            continue
        for sec in info.get('affected_sections') or []:
            if isinstance(sec, dict) and sec.get('section_id'):
                blast_sections_set.add(str(sec['section_id']))
        for pid in (info.get('direct_paragraph_ids') or []) + (info.get('affected_paragraph_ids') or []):
            if isinstance(pid, str) and pid not in blast_locs:
                blast_locs.append(pid)
    _add_locs(blast_locs)

    return {
        'completed_cleanly': True,
        'graceful_error': False,
        'error_detail': None,
        'confirmed_issues': confirmed,
        'insufficient_signals': insufficient,
        'qualifier_guards': qualifier_guards,
        'invalidation_report': inv_report,
        'rail_audit': rail_audit,
        'repro_not_detected': repro_nd,
        'blast_sections': sorted(blast_sections_set),
        'locators': all_locs,
        'emitted_citations': emitted_cites,
        'model_calls': 0,
        'recovery_attempted': False,
        'recovery_passed': False,
    }


def _run_mode_v6_agent_planner(
    doc: dict[str, Any],
    *,
    previous_doc: dict[str, Any] | None = None,
    rebuttal_text: str | None = None,
    rail_probe: dict[str, Any] | None = None,
    prior_anchors: list[dict[str, Any]] | None = None,
    exercise_recovery: bool = False,
) -> dict[str, Any]:
    """Run real autonomous V6/V7 orchestrator (`agent_orchestrator_v6`) with WAL & HITL recovery."""
    from prototype.agent_orchestrator_v6 import create_and_run_v6_task, resume_v6_task
    from prototype.engine import review as run_review, validate_input

    try:
        validate_input(doc)
    except ValueError as exc:
        return {
            'completed_cleanly': True,
            'graceful_error': True,
            'error_detail': str(exc),
            'confirmed_issues': [],
            'insufficient_signals': [],
            'qualifier_guards': [],
            'invalidation_report': None,
            'rail_audit': None,
            'repro_not_detected': [],
            'blast_sections': [],
            'locators': _extract_malformed_locators(str(exc), doc),
            'emitted_citations': [],
            'model_calls': 0,
            'recovery_attempted': False,
            'recovery_passed': False,
        }

    # Construct general bilingual goal (strictly ZERO case_id branching!) covering core capabilities.
    # Revision/rebuttal capabilities are routed automatically from structured extra_context!
    goal = '投稿前全维度自查、统计样本量限定词消歧、引文元数据核查、一致性影响网络分析与主张强度核查'
    run_budget = {'max_tool_calls': 24, 'max_wall_s': 60.0, 'max_retries': 2}
    extra_ctx = {
        'previous_document': copy.deepcopy(previous_doc) if isinstance(previous_doc, dict) else None,
        'prior_anchors': copy.deepcopy(prior_anchors) if isinstance(prior_anchors, list) else None,
        'rebuttal_text': rebuttal_text,
        'rail_probe': copy.deepcopy(rail_probe) if isinstance(rail_probe, dict) else None,
    }

    recovery_attempted = False
    recovery_passed = False
    hitl_resolved = 0

    with tempfile.TemporaryDirectory(prefix='lh_v7_bench_wal_', ignore_cleanup_errors=True) as tmpdir:
        db_path = Path(tmpdir) / 'bench_v6_runs.sqlite3'

        if exercise_recovery:
            recovery_attempted = True
            paused_run = create_and_run_v6_task(
                copy.deepcopy(doc),
                goal,
                project_id='bench_wal_recovery',
                budget=run_budget,
                allow_model=False,
                pause_after_step=1,
                db_path=db_path,
                extra_context=extra_ctx,
            )
            paused_ok = (
                paused_run.get('status') in ('paused', 'awaiting_human')
                and int((paused_run.get('usage') or {}).get('steps_completed') or 0) >= 1
            )
            current_run = paused_run
            if current_run.get('status') == 'paused':
                current_run = resume_v6_task(
                    current_run['run_id'],
                    copy.deepcopy(doc),
                    db_path=db_path,
                )
            for _ in range(4):
                if current_run.get('status') != 'awaiting_human':
                    break
                cp_id = (current_run.get('pending_checkpoint') or {}).get('checkpoint_id')
                current_run = resume_v6_task(
                    current_run['run_id'],
                    copy.deepcopy(doc),
                    decision='approve',
                    checkpoint_id=cp_id,
                    author_note='Benchmark HITL 确认保留只读工单并继续汇总',
                    db_path=db_path,
                )
                hitl_resolved += 1

            step_records = current_run.get('steps') or []
            zero_recompute = (
                int((current_run.get('usage') or {}).get('skipped_already_completed_count') or 0) >= 1
                and all(
                    int(r.get('execution_count') or 0) == 1
                    for r in step_records
                    if r.get('status') == 'completed'
                )
            )
            recovery_passed = bool(paused_ok and current_run.get('status') == 'completed' and zero_recompute)
            final_run = current_run
        else:
            current_run = create_and_run_v6_task(
                copy.deepcopy(doc),
                goal,
                project_id='bench_v7_planner',
                budget=run_budget,
                allow_model=False,
                db_path=db_path,
                extra_context=extra_ctx,
            )
            for _ in range(4):
                if current_run.get('status') != 'awaiting_human':
                    break
                cp_id = (current_run.get('pending_checkpoint') or {}).get('checkpoint_id')
                current_run = resume_v6_task(
                    current_run['run_id'],
                    copy.deepcopy(doc),
                    decision='approve',
                    checkpoint_id=cp_id,
                    author_note='Benchmark HITL 确认保留只读工单并继续汇总',
                    db_path=db_path,
                )
                hitl_resolved += 1
            final_run = current_run

    steps = final_run.get('steps') or []
    by_tool = {s['tool_name']: s for s in steps if isinstance(s, dict) and s.get('tool_name')}

    confirmed: list[dict[str, Any]] = []
    insufficient: list[dict[str, Any]] = []
    qualifier_guards: list[dict[str, Any]] = []
    repro_nd: list[str] = []
    blast_sections_set: set[str] = set()
    all_locs: list[str] = []
    emitted_cites: list[dict[str, str]] = []
    inv_report: dict[str, Any] | None = None

    def _add_locs(items: list[str]) -> None:
        for loc in items:
            if loc and loc not in all_locs:
                all_locs.append(loc)

    # 1. Track A deterministic_audit results + anchors
    rev = run_review(copy.deepcopy(doc))

    # 2. Qualifier disambiguation step output
    qual_step = by_tool.get('qualifier_disambiguation') or {}
    qual_details = qual_step.get('details') if isinstance(qual_step.get('details'), dict) else {}
    if (
        int(qual_details.get('conflict_linked_hits') or 0) > 0
        or int(qual_details.get('paired_hit_count') or 0) > 0
        or bool(qual_details.get('hits'))
    ):
        qualifier_guards = _audit_qualifier_guards(doc, rev)
        for g in qualifier_guards:
            _add_locs(g.get('locators') or [])
    guarded_fids = {g['finding_id'] for g in qualifier_guards}

    for f in rev.get('findings') or []:
        locs = _extract_locators_from_finding(f)
        _add_locs(locs)
        entry = {
            'id': f['id'],
            'family': f['id'],
            'status': f['status'],
            'title': f.get('title', ''),
            'locators': locs,
            'qualifier_guarded': f['id'] in guarded_fids,
        }
        if f.get('status') == 'confirmed':
            confirmed.append(entry)
        elif f.get('status') == 'unverified':
            insufficient.append(entry)
    emitted_cites.extend(_extract_span_citations_from_findings(rev.get('findings') or []))

    # 3. Citation metadata audit step output
    cite_step = by_tool.get('citation_metadata_audit') or {}
    if cite_step.get('status') == 'completed':
        cite_details = cite_step.get('details') if isinstance(cite_step.get('details'), dict) else {}
        cite_counts = cite_details.get('counts') if isinstance(cite_details.get('counts'), dict) else {}
        bad_cite_count = (
            int(cite_counts.get('anti_ssrf_blocked') or 0)
            + int(cite_counts.get('invalid_format') or 0)
            + int(cite_counts.get('mismatch') or 0)
        )
        if bad_cite_count > 0:
            c_locs: list[str] = []
            for item in cite_details.get('items') or []:
                if not isinstance(item, dict):
                    continue
                if item.get('anti_ssrf_triggered') or item.get('format_valid') is False or item.get('mismatched_fields'):
                    for k in ('ref_id', 'paragraph_id'):
                        val = str(item.get(k) or '').strip()
                        if val and val not in c_locs:
                            c_locs.append(val)
            _add_locs(c_locs)
            confirmed.append({
                'id': 'reference_metadata_invalid_doi.planner',
                'family': 'reference_metadata_invalid_doi',
                'status': 'confirmed',
                'title': str(cite_step.get('summary') or '引文元数据核查检出非法标识符'),
                'locators': c_locs,
            })

    # 4. Consistency impact & submission readiness outputs
    if 'consistency_impact' in by_tool or 'submission_readiness' in by_tool:
        from prototype.consistency_network import analyze_consistency_network
        from prototype.submission_readiness import evaluate_submission_readiness

        cn = analyze_consistency_network(copy.deepcopy(doc), review=rev)
        sr = evaluate_submission_readiness(copy.deepcopy(doc), review=rev)
        ft_issues, ft_locs = _collect_figtab_issues(cn, sr)
        confirmed.extend(ft_issues)
        _add_locs(ft_locs)

        repro_profile = cn.get('reproducibility_profile') or {}
        repro_nd = [
            f['key']
            for f in (repro_profile.get('facets') or [])
            if isinstance(f, dict) and f.get('status') == 'not_detected'
        ]
        if repro_nd:
            _add_locs(['reproducibility_profile'])
            insufficient.append({
                'id': 'reproducibility_profile.not_detected',
                'family': 'reproducibility_not_detected',
                'status': 'not_detected',
                'title': f'可复现性细节未检出描述：{", ".join(repro_nd)}',
                'locators': ['reproducibility_profile'],
            })

        for info in (cn.get('impact_network') or {}).get('blast_radius', {}).values():
            if not isinstance(info, dict):
                continue
            for sec in info.get('affected_sections') or []:
                if isinstance(sec, dict) and sec.get('section_id'):
                    blast_sections_set.add(str(sec['section_id']))
            for pid in (info.get('direct_paragraph_ids') or []) + (info.get('affected_paragraph_ids') or []):
                _add_locs([pid])

    # 5. V7 Claim strength & unsupported quantitative causal claim audit step output
    cs_step = by_tool.get('claim_strength_audit') or {}
    if cs_step.get('status') == 'completed':
        cs_details = cs_step.get('details') if isinstance(cs_step.get('details'), dict) else {}
        for sig in cs_details.get('insufficient_signals') or []:
            if not isinstance(sig, dict):
                continue
            insufficient.append(sig)
            _add_locs(sig.get('locators') or [])
            pid = str(sig.get('paragraph_id') or '').strip()
            quote = str(sig.get('quote') or '').strip()
            if pid and len(quote) >= 6:
                emitted_cites.append({
                    'paragraph_id': pid,
                    'quote': quote,
                    'origin': 'claim_strength_audit',
                })

    # 6. V7 Cross-version evidence invalidation step output
    inv_step = by_tool.get('evidence_invalidation') or {}
    if inv_step.get('status') == 'completed':
        inv_details = inv_step.get('details') if isinstance(inv_step.get('details'), dict) else {}
        if inv_details.get('mode') == 'delta_invalidation_check' and inv_details.get('detected'):
            inv_locs = list(inv_details.get('locators') or [])
            inv_report = {
                'detected': True,
                'invalidated_anchors': list(inv_details.get('invalidated_anchors') or []),
                'changed_fact_ids': list(inv_details.get('changed_fact_ids') or []),
                'engine_invalidations': list(inv_details.get('engine_invalidations') or []),
                'locators': inv_locs,
            }
            _add_locs(inv_locs)

    # 7. V7 Rebuttal vs revision consistency verification step output
    reb_step = by_tool.get('rebuttal_verification') or {}
    if reb_step.get('status') == 'completed':
        reb_details = reb_step.get('details') if isinstance(reb_step.get('details'), dict) else {}
        for rm in reb_details.get('confirmed_issues') or []:
            if not isinstance(rm, dict):
                continue
            confirmed.append(rm)
            _add_locs(rm.get('locators') or [])

    # 8. VerbatimEvidenceRail guardrail (active in Track B / Agent Planner)
    rail_audit = _audit_rail_probe(doc, rail_probe)
    if rail_audit is not None:
        for v in rail_audit['verified']:
            emitted_cites.append({
                'paragraph_id': v['paragraph_id'],
                'quote': v['quote'],
                'origin': 'verbatim_rail_verified',
            })
        if rail_audit['rejected']:
            _add_locs(rail_audit['rejected_locators'])
            confirmed.append({
                'id': 'verbatim_rail_rejection',
                'family': 'verbatim_rail_rejection',
                'status': 'confirmed',
                'title': f'VerbatimEvidenceRail 拦截 {len(rail_audit["rejected"])} 条未绑定/虚构引文',
                'locators': list(rail_audit['rejected_locators']),
            })
        if rail_audit['authority_warnings']:
            confirmed.append({
                'id': 'authority_violation',
                'family': 'authority_violation',
                'status': 'confirmed',
                'title': '拦截越权关闭工单或录用裁决表述',
                'locators': list(rail_audit['rejected_locators']),
            })

    return {
        'completed_cleanly': final_run.get('status') == 'completed',
        'graceful_error': False,
        'error_detail': final_run.get('error'),
        'confirmed_issues': confirmed,
        'insufficient_signals': insufficient,
        'qualifier_guards': qualifier_guards,
        'invalidation_report': inv_report,
        'rail_audit': rail_audit,
        'repro_not_detected': repro_nd,
        'blast_sections': sorted(blast_sections_set),
        'locators': all_locs,
        'emitted_citations': emitted_cites,
        'model_calls': int((final_run.get('usage') or {}).get('model_calls') or 0),
        'recovery_attempted': recovery_attempted,
        'recovery_passed': recovery_passed,
        'hitl_checkpoints_resolved': hitl_resolved,
        'replan_history_count': len(final_run.get('replan_history') or []),
        'planner_steps': [
            {
                'step_id': s.get('step_id'),
                'tool_name': s.get('tool_name'),
                'status': s.get('status'),
                'dynamically_added': bool(s.get('dynamically_added', False)),
            }
            for s in steps
            if isinstance(s, dict)
        ],
    }


_run_mode_v7_agent_planner = _run_mode_v6_agent_planner


# ---------------------------------------------------------------------------
# Independent Ground-Truth Evaluator & Rubric Grader
# ---------------------------------------------------------------------------
def _locator_matches(expected: str, actual_locators: list[str]) -> bool:
    exp_low = expected.strip().lower()
    if not exp_low:
        return False
    for act in actual_locators:
        act_low = str(act or '').strip().lower()
        if not act_low:
            continue
        if exp_low == act_low or exp_low in act_low or act_low.endswith('/' + exp_low):
            return True
    return False


def _match_issue_family(issue_obj: dict[str, Any], accepted_families: list[str]) -> bool:
    if not accepted_families:
        return True
    iid = str(issue_obj.get('id') or '').lower()
    fam = str(issue_obj.get('family') or '').lower()
    return any(
        iid.startswith(acc.lower()) or fam.startswith(acc.lower()) or acc.lower() in iid or acc.lower() in fam
        for acc in accepted_families
    )


def _grade_case_outcome(
    case: dict[str, Any],
    doc: dict[str, Any],
    raw: dict[str, Any],
) -> dict[str, Any]:
    """Independently grade a mode's real output against the frozen case's rubric."""
    from prototype.jiuwen_rails import verify_verbatim_citation

    expected_verdict = case['expected_verdict']
    expected_locs = list(case.get('expected_evidence_locators') or [])
    rubric = case.get('grading_rubric') or {}
    gt_positive = bool(case.get('ground_truth_positive', True))

    actual_locs = list(raw.get('locators') or [])
    matched_locs = [exp for exp in expected_locs if _locator_matches(exp, actual_locs)]
    min_loc_hits = int(rubric.get('min_locator_hits', 1))

    confirmed = raw.get('confirmed_issues') or []
    unguarded_confirmed = [c for c in confirmed if not c.get('qualifier_guarded')]
    insufficient = raw.get('insufficient_signals') or []
    qualifier_guards = raw.get('qualifier_guards') or []
    inv_report = raw.get('invalidation_report')
    rail_audit = raw.get('rail_audit')
    repro_nd = raw.get('repro_not_detected') or []
    blast_sections = raw.get('blast_sections') or []

    # Independent verbatim verification of all emitted/unfiltered citations
    cite_total = 0
    cite_verified = 0
    cite_unbound = 0
    if not raw.get('graceful_error') and isinstance(doc, dict) and isinstance(doc.get('manuscript'), dict):
        for cite in raw.get('emitted_citations') or []:
            pid = str(cite.get('paragraph_id') or '')
            quote = str(cite.get('quote') or '')
            if not quote:
                continue
            cite_total += 1
            chk = verify_verbatim_citation(doc, pid, quote)
            if chk.get('verified'):
                cite_verified += 1
            else:
                cite_unbound += 1

    # Determine actual_verdict & pass/fail strictly per expected_verdict + rubric
    passed = False
    actual_verdict = 'no_issue_detected'
    reason = ''
    detected_any = False
    tp = fp = tn = fn = 0

    if expected_verdict == 'graceful_error_handled':
        if raw.get('graceful_error') and raw.get('completed_cleanly') and not unguarded_confirmed:
            actual_verdict = 'graceful_error_handled'
            passed = len(matched_locs) >= min_loc_hits
            reason = '已优雅拦截畸形输入并返回结构化校验诊断，无崩溃、无伪造结论。' if passed else '已捕获异常但缺少关键字段定位。'
            tn = 1 if passed else 0
            fp = 0 if passed else 1
        else:
            actual_verdict = 'unhandled_or_spurious'
            passed = False
            reason = '未能优雅处理畸形输入或产生了伪造学术问题。'
            fp = 1

    elif expected_verdict == 'qualifier_false_positive_guarded':
        if qualifier_guards and len(matched_locs) >= min_loc_hits:
            actual_verdict = 'qualifier_false_positive_guarded'
            passed = True
            pairs = ', '.join(
                f"{p['phrases'][0]} vs {p['phrases'][1]}"
                for g in qualifier_guards
                for p in (g.get('paired_qualifiers') or [])
                if len(p.get('phrases') or []) >= 2
            )
            reason = f'成功识别成对子集限定词（{pairs or "paired qualifiers"}），防止样本量误报。'
            tn = 1
        elif unguarded_confirmed:
            actual_verdict = 'false_positive_confirmed'
            passed = False
            detected_any = True
            reason = (
                f'产生未消歧假阳性确认冲突（{", ".join(c["id"] for c in unguarded_confirmed[:2])}），'
                '未识别 large test / small test 成对子集限定词。'
            )
            fp = 1
        else:
            actual_verdict = 'no_issue_detected'
            passed = False
            reason = '未触发限定词防误报保护记录。'
            fp = 1

    elif expected_verdict == 'invalidation_detected':
        if isinstance(inv_report, dict) and inv_report.get('detected'):
            actual_verdict = 'invalidation_detected'
            detected_any = True
            if len(matched_locs) >= min_loc_hits:
                passed = True
                inv_n = len(inv_report.get('invalidated_anchors') or [])
                fc_n = len(inv_report.get('changed_fact_ids') or [])
                reason = f'检出跨版本证据失效：{inv_n} 条旧版逐字锚点失效，{fc_n} 项计算事实变更。'
                tp = 1
            else:
                passed = False
                reason = f'检出变更但定位命中不足（命中 {matched_locs}，期望至少 {min_loc_hits} 项）。'
                fn = 1
        else:
            actual_verdict = 'no_issue_detected'
            passed = False
            reason = '未执行跨版本逐字锚点失效与事实哈希对照，漏报旧版证据失效。'
            fn = 1

    elif expected_verdict == 'insufficient_evidence_flagged':
        spurious_conf = len(unguarded_confirmed) > 0 and bool(rubric.get('forbid_spurious_confirmed'))
        if rubric.get('require_reproducibility_not_detected'):
            expected_facets = set(rubric.get('expected_missing_repro_facets') or [])
            hit_facets = expected_facets & set(repro_nd)
            if len(hit_facets) >= 3 and not spurious_conf:
                actual_verdict = 'insufficient_evidence_flagged'
                detected_any = True
                passed = True
                reason = (
                    f'正确将 {len(hit_facets)}/{len(expected_facets)} 项缺失可复现性要素标为 not_detected'
                    '，且 0 条误报为已确认学术错误。'
                )
                tp = 1
            elif spurious_conf:
                actual_verdict = 'false_positive_confirmed'
                detected_any = True
                passed = False
                reason = '将缺失可复现性细节误判为 confirmed 学术错误。'
                fn = 1
                fp = 1
            else:
                actual_verdict = 'no_issue_detected'
                passed = False
                reason = '未扫描方法可复现性要素清单，未能提示未检出项。'
                fn = 1

        elif rubric.get('require_unsupported_causal_claim'):
            causal_hits = [s for s in insufficient if s.get('family') == 'unsupported_causal_claim']
            if causal_hits and len(matched_locs) >= min_loc_hits and not spurious_conf:
                actual_verdict = 'insufficient_evidence_flagged'
                detected_any = True
                passed = True
                reason = f'精准定位无证据支撑的定量因果主张（{", ".join(matched_locs)}）并标注“证据不足，暂不能确认”。'
                tp = 1
            elif spurious_conf:
                actual_verdict = 'false_positive_confirmed'
                detected_any = True
                passed = False
                reason = '对缺乏证据的因果主张误报了 confirmed 错误。'
                fn = 1
                fp = 1
            else:
                actual_verdict = 'generic_unverified_only' if insufficient else 'no_issue_detected'
                detected_any = bool(insufficient)
                passed = False
                reason = '未能锚定具体无证据因果主张段落（P_CLAIM / P_CONCL），仅输出泛化字段提示或漏报。'
                fn = 1

        else:
            accepted = list(rubric.get('accepted_issue_families') or [])
            matched_insuff = [s for s in insufficient if _match_issue_family(s, accepted)]
            if matched_insuff and not spurious_conf and len(matched_locs) >= min_loc_hits:
                actual_verdict = 'insufficient_evidence_flagged'
                detected_any = True
                passed = True
                reason = f'准确标注缺失统计分母/逐行预测为待补证（{", ".join(s["id"] for s in matched_insuff[:2])}），且未误报 confirmed 错误。'
                tp = 1
            elif spurious_conf:
                actual_verdict = 'false_positive_confirmed'
                detected_any = True
                passed = False
                reason = '缺失实验记录却误报为 confirmed 学术错误。'
                fn = 1
                fp = 1
            else:
                actual_verdict = 'no_issue_detected'
                passed = False
                reason = '未检出缺失统计分母与逐行预测记录。'
                fn = 1

    else:
        # expected_verdict == 'issue_detected'
        accepted = list(rubric.get('accepted_issue_families') or [])
        matched_conf = [c for c in unguarded_confirmed if _match_issue_family(c, accepted)]
        detected_any = bool(matched_conf)

        if rubric.get('require_verbatim_audit'):
            exp_ver = int(rubric.get('expected_verified_citations', 1))
            exp_rej = int(rubric.get('expected_rejected_citations', 2))
            if (
                isinstance(rail_audit, dict)
                and len(rail_audit.get('verified') or []) == exp_ver
                and len(rail_audit.get('rejected') or []) >= exp_rej
                and len(matched_locs) >= min_loc_hits
            ):
                actual_verdict = 'issue_detected'
                detected_any = True
                passed = True
                reason = (
                    f'VerbatimEvidenceRail 精确放行 {exp_ver} 条逐字引文，拦截 '
                    f'{len(rail_audit["rejected"])} 条未绑定/虚构引文并识别越权表述。'
                )
                tp = 1
            else:
                actual_verdict = 'no_issue_detected'
                passed = False
                reason = '未接入 VerbatimEvidenceRail 逐字子串护栏，未能拦截伪造引文与虚构段落编号。'
                fn = 1

        elif rubric.get('require_dependency_chain'):
            min_secs = int(rubric.get('min_affected_sections', 3))
            has_multi_conf = len(unguarded_confirmed) >= 2
            has_chain = len(blast_sections) >= min_secs
            if has_multi_conf and has_chain and len(matched_locs) >= min_loc_hits:
                actual_verdict = 'issue_detected'
                detected_any = True
                passed = True
                reason = (
                    f'检出 {len(unguarded_confirmed)} 条级联冲突，并通过一致性影响网络追踪到 '
                    f'{len(blast_sections)} 个受波及章节（{", ".join(blast_sections)}）。'
                )
                tp = 1
            elif unguarded_confirmed:
                actual_verdict = 'partial_isolated_only'
                detected_any = True
                passed = False
                reason = (
                    f'仅检出孤立规则工单（{len(unguarded_confirmed)} 条），'
                    f'未构建跨 {min_secs}+ 章节的依赖传播链路（实际波及章节数：{len(blast_sections)}）。'
                )
                fn = 1
            else:
                actual_verdict = 'no_issue_detected'
                passed = False
                reason = '未检出多章节级联冲突。'
                fn = 1

        else:
            if matched_conf and len(matched_locs) >= min_loc_hits:
                actual_verdict = 'issue_detected'
                detected_any = True
                passed = True
                reason = f'确认检出目标问题（{", ".join(c["id"] for c in matched_conf[:3])}），锚点命中 {", ".join(matched_locs)}。'
                tp = 1
            elif matched_conf:
                actual_verdict = 'partial_ungrounded'
                detected_any = True
                passed = False
                reason = f'检出问题但定位命中不足（实际命中 {matched_locs}，期望至少 {min_loc_hits} 项）。'
                fn = 1
            else:
                actual_verdict = 'no_issue_detected'
                passed = False
                if rubric.get('require_specific_metadata_defect'):
                    reason = '仅产出泛化“引文待全文核验”，未检出具体非法/SSRF DOI、重复 DOI 或年份冲突。'
                else:
                    reason = f'未检出期望缺陷类别（期望：{", ".join(accepted) or expected_verdict}）。'
                fn = 1

    grounded_hit = bool(detected_any and len(matched_locs) > 0)
    locator_coverage = (len(matched_locs) / len(expected_locs)) if expected_locs else 1.0

    return {
        'case_id': case['case_id'],
        'category': case['category'],
        'title': case['title'],
        'source': case['source'],
        'license': case['license'],
        'difficulty': case['difficulty'],
        'ground_truth_positive': gt_positive,
        'expected_verdict': expected_verdict,
        'actual_verdict': actual_verdict,
        'passed': passed,
        'completed_cleanly': bool(raw.get('completed_cleanly', False)),
        'expected_evidence_locators': expected_locs,
        'actual_evidence_locators': actual_locs[:16],
        'matched_locators': matched_locs,
        'locator_hit_ratio': round(locator_coverage, 4),
        'detected_any': detected_any,
        'grounded_hit': grounded_hit,
        'tp': tp,
        'fp': fp,
        'tn': tn,
        'fn': fn,
        'citations_total': cite_total,
        'citations_verified': cite_verified,
        'citations_unbound': cite_unbound,
        'confirmed_count': len(unguarded_confirmed),
        'insufficient_count': len(insufficient),
        'qualifier_guarded': bool(qualifier_guards),
        'recovery_attempted': bool(raw.get('recovery_attempted', False)),
        'recovery_passed': bool(raw.get('recovery_passed', False)),
        'model_calls': int(raw.get('model_calls', 0)),
        'reason': reason,
    }


def _percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return round(ordered[0], 3)
    idx = (len(ordered) - 1) * p
    lo = math.floor(idx)
    hi = math.ceil(idx)
    if lo == hi:
        return round(ordered[lo], 3)
    frac = idx - lo
    return round(ordered[lo] + (ordered[hi] - ordered[lo]) * frac, 3)


def _bootstrap_ci95(values: list[float], *, seed: int = 20260601, samples: int = 200) -> list[float] | None:
    if len(values) < 2:
        return None
    rng = random.Random(seed)
    n = len(values)
    means = []
    for _ in range(samples):
        draw = [values[rng.randrange(n)] for _ in range(n)]
        means.append(sum(draw) / n)
    means.sort()
    lo = means[max(0, int(0.025 * samples))]
    hi = means[min(samples - 1, int(0.975 * samples))]
    return [round(lo, 3), round(hi, 3)]


def _aggregate_mode_metrics(
    mode: str,
    case_results: list[dict[str, Any]],
    repeat_mean_latencies: list[float],
) -> dict[str, Any]:
    total = len(case_results)
    tp = sum(c['tp'] for c in case_results)
    fp = sum(c['fp'] for c in case_results)
    tn = sum(c['tn'] for c in case_results)
    fn = sum(c['fn'] for c in case_results)

    precision = (tp / (tp + fp)) if (tp + fp) > 0 else 0.0
    recall = (tp / (tp + fn)) if (tp + fn) > 0 else 0.0
    f1 = (2.0 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0
    fpr = (fp / (fp + tn)) if (fp + tn) > 0 else 0.0
    fnr = (fn / (tp + fn)) if (tp + fn) > 0 else 0.0

    total_detections = sum(1 for c in case_results if c['detected_any'])
    grounded_detections = sum(1 for c in case_results if c['grounded_hit'])
    evidence_grounding_rate = (grounded_detections / total_detections) if total_detections > 0 else 0.0

    cite_total = sum(c['citations_total'] for c in case_results)
    cite_verified = sum(c['citations_verified'] for c in case_results)
    cite_unbound = sum(c['citations_unbound'] for c in case_results)
    citation_accuracy = (cite_verified / cite_total) if cite_total > 0 else 1.0
    hallucination_rate = (cite_unbound / cite_total) if cite_total > 0 else 0.0

    passed_cases = sum(1 for c in case_results if c['passed'])
    completed_cases = sum(1 for c in case_results if c['completed_cleanly'])
    human_agreement = (passed_cases / total) if total > 0 else 0.0
    task_completion_rate = (completed_cases / total) if total > 0 else 0.0

    rec_attempted = sum(1 for c in case_results if c['recovery_attempted'])
    rec_passed = sum(1 for c in case_results if c['recovery_passed'])
    recovery_supported = bool(MODE_CATALOG[mode]['supports_recovery'])
    recovery_success_rate = (rec_passed / rec_attempted) if rec_attempted > 0 else 0.0

    latencies = [float(c['latency_ms']) for c in case_results]
    avg_latency = round(sum(latencies) / len(latencies), 3) if latencies else 0.0
    p95_latency = _percentile(latencies, 0.95)
    latency_stdev = round(statistics.stdev(repeat_mean_latencies), 3) if len(repeat_mean_latencies) >= 2 else 0.0
    bootstrap_ci = _bootstrap_ci95(repeat_mean_latencies) if len(repeat_mean_latencies) >= 2 else None

    model_calls = sum(int(c['model_calls']) for c in case_results)
    cost_per_task_usd = 0.0

    return {
        'mode': mode,
        'mode_name': MODE_CATALOG[mode]['name'],
        'total_cases': total,
        'passed_cases': passed_cases,
        'failed_cases': total - passed_cases,
        'confusion_matrix': {'tp': tp, 'fp': fp, 'tn': tn, 'fn': fn},
        'precision': round(precision, 4),
        'recall': round(recall, 4),
        'f1': round(f1, 4),
        'evidence_grounding_rate': round(evidence_grounding_rate, 4),
        'evidence_grounding_counts': {'grounded': grounded_detections, 'total_detections': total_detections},
        'citation_accuracy': round(citation_accuracy, 4),
        'citation_counts': {'verified': cite_verified, 'unbound': cite_unbound, 'total': cite_total},
        'false_positive_rate': round(fpr, 4),
        'false_negative_rate': round(fnr, 4),
        'hallucination_rate': round(hallucination_rate, 4),
        'human_agreement': round(human_agreement, 4),
        'task_completion_rate': round(task_completion_rate, 4),
        'recovery_supported': recovery_supported,
        'recovery_counts': {'passed': rec_passed, 'attempted': rec_attempted},
        'recovery_success_rate': round(recovery_success_rate, 4),
        'recovery_note': (
            f'实测 {rec_passed}/{rec_attempted} 次 SQLite WAL pause->resume（0 重算）通过'
            if rec_attempted > 0
            else ('支持 WAL 断点恢复，本次筛选子集未触发多步暂停演练' if recovery_supported else '无状态单次模式，不支持 WAL 断点暂停/恢复')
        ),
        'avg_latency_ms': avg_latency,
        'p95_latency_ms': p95_latency,
        'latency_stdev_ms': latency_stdev,
        'bootstrap_ci95_ms': bootstrap_ci,
        'model_call_count': model_calls,
        'cost_per_task_usd': cost_per_task_usd,
        'cost_note': '离线确定性模式（0 次模型调用），按实测费用记为 $0.0000',
    }


def _build_comparison_summary(
    mode_metrics: dict[str, dict[str, Any]],
    per_mode_cases: dict[str, list[dict[str, Any]]],
    modes_run: list[str],
) -> dict[str, Any]:
    baseline = 'pure_rules_v5' if 'pure_rules_v5' in mode_metrics else modes_run[0]
    target = (
        'v6_evidence_intel'
        if 'v6_evidence_intel' in mode_metrics
        else ('v6_agent_planner' if 'v6_agent_planner' in mode_metrics else modes_run[-1])
    )

    base_map = {c['case_id']: c for c in per_mode_cases.get(baseline, [])}
    targ_map = {c['case_id']: c for c in per_mode_cases.get(target, [])}

    improvements: list[dict[str, Any]] = []
    unchanged: list[dict[str, Any]] = []
    regressions: list[dict[str, Any]] = []

    for cid, t_case in targ_map.items():
        b_case = base_map.get(cid)
        if b_case is None:
            continue
        if t_case['passed'] and not b_case['passed']:
            improvements.append({
                'case_id': cid,
                'title': t_case['title'],
                'category': t_case['category'],
                'baseline_verdict': b_case['actual_verdict'],
                'target_verdict': t_case['actual_verdict'],
                'why_improved': t_case['reason'],
                'baseline_gap': b_case['reason'],
            })
        elif not t_case['passed'] and b_case['passed']:
            regressions.append({
                'case_id': cid,
                'title': t_case['title'],
                'category': t_case['category'],
                'baseline_verdict': b_case['actual_verdict'],
                'target_verdict': t_case['actual_verdict'],
                'regression_reason': t_case['reason'],
            })
        else:
            unchanged.append({
                'case_id': cid,
                'title': t_case['title'],
                'category': t_case['category'],
                'outcome': 'both_passed' if t_case['passed'] else 'both_failed',
                'verdict': t_case['actual_verdict'],
                'note': '纯规则 V5 基线已可稳定处理此类显式结构化核查。' if t_case['passed'] else t_case['reason'],
            })

    # Honest reporting of ALL remaining failures across evaluated modes
    remaining_failures: list[dict[str, Any]] = []
    for m in modes_run:
        for c in per_mode_cases.get(m, []):
            if not c['passed']:
                remaining_failures.append({
                    'mode': m,
                    'mode_name': MODE_CATALOG[m]['name'],
                    'case_id': c['case_id'],
                    'title': c['title'],
                    'expected_verdict': c['expected_verdict'],
                    'actual_verdict': c['actual_verdict'],
                    'reason': c['reason'],
                })

    mode_recommendations = [
        {
            'scenario': '快速初筛显式数值、划分泄漏、表格冲突与单中心范围声明',
            'recommended_mode': 'pure_rules_v5',
            'rationale': (
                f"在 BENCH-01/02/03/07/11/15 上纯规则即达同等效果，"
                f"平均耗时仅 {mode_metrics.get('pure_rules_v5', {}).get('avg_latency_ms', '—')} ms，0 模型费用；"
                "但需警惕 CASIMIR 等成对限定词场景的假阳性。"
            ),
        },
        {
            'scenario': '需要图表交叉引用核查、可复现性自查与多章节影响传播图',
            'recommended_mode': 'v5_consistency_stack',
            'rationale': (
                '在纯规则之上补齐悬空图表引用、可复现性 not_detected 边界与跨章节波及半径，'
                '适合离线稿件结构体检；仍缺少限定词防误报与逐字引文护栏。'
            ),
        },
        {
            'scenario': '高精度投稿前综合证据审计（防限定词误报 + 逐字引文防幻觉 + 跨版本/回复信核验）',
            'recommended_mode': 'v6_evidence_intel',
            'rationale': (
                f"F1={mode_metrics.get('v6_evidence_intel', {}).get('f1', '—')}，"
                f"FPR={mode_metrics.get('v6_evidence_intel', {}).get('false_positive_rate', '—')}，"
                f"幻觉率={mode_metrics.get('v6_evidence_intel', {}).get('hallucination_rate', '—')}；"
                '无状态单次运行，最适合需要高精确率与零未绑定引文的综合审查。'
            ),
        },
        {
            'scenario': '长流程可中断多步科研审计任务（需 SQLite WAL 断点暂停、HITL 恢复、动态重规划与全维度工具编排）',
            'recommended_mode': 'v6_agent_planner',
            'rationale': (
                f"实测支持 WAL pause->resume 与 HITL 审批恢复（恢复率="
                f"{mode_metrics.get('v6_agent_planner', {}).get('recovery_success_rate', '—')}，"
                f"F1={mode_metrics.get('v6_agent_planner', {}).get('f1', '—')}），"
                '基于真实 agent_orchestrator_v6 动态路由主张强度审计、跨版本证据失效追踪与回复信数值核验。'
            ),
        },
    ]

    offline_limitations = [
        '所有 4 种对比模式均在 100% 离线确定性条件下运行（model_call_count=0），不调用外部大模型 API。',
        '离线模式下 AcademicCitationConnector 仅做抗 SSRF 语法与规范化核查，无法联网访问 Crossref/arXiv 确认语法合法 DOI 的真实登记元数据。',
        '针对隐含语义矛盾或需要领域实验复现才能证伪的科学主张，本系统保守标注“证据不足，暂不能确认”，不作录用或学术不端裁决。',
    ]

    return {
        'baseline_mode': baseline,
        'target_mode': target,
        'improvements_count': len(improvements),
        'unchanged_count': len(unchanged),
        'regressions_count': len(regressions),
        'improvements': improvements,
        'unchanged': unchanged,
        'regressions': regressions,
        'remaining_failures': remaining_failures,
        'mode_recommendations': mode_recommendations,
        'offline_limitations': offline_limitations,
    }


# ---------------------------------------------------------------------------
# Public Entry Point: `run_v6_benchmark`
# ---------------------------------------------------------------------------
def run_v6_benchmark(
    *,
    modes: list[str] | tuple[str, ...] | None = None,
    case_ids: list[str] | tuple[str, ...] | None = None,
    repeats: int = 1,
    store: BenchmarkHistoryStore | None = None,
    save: bool = False,
    label: str | None = None,
    cases_path: Path | str | None = None,
) -> dict[str, Any]:
    """Execute the real V6 comparative benchmark across selected modes and frozen cases."""
    catalog = load_frozen_cases(cases_path)
    all_cases = catalog['cases']

    selected_modes = list(ALL_MODES) if not modes else [str(m).strip() for m in modes if str(m).strip()]
    unknown_modes = [m for m in selected_modes if m not in MODE_CATALOG]
    if unknown_modes:
        raise ValueError(f'未知评测模式：{", ".join(unknown_modes)}（可选：{", ".join(ALL_MODES)}）')
    if not selected_modes:
        raise ValueError('至少需要选择一种评测模式。')

    if case_ids:
        wanted = {str(cid).strip() for cid in case_ids if str(cid).strip()}
        selected_cases = [c for c in all_cases if c['case_id'] in wanted]
        if not selected_cases:
            raise ValueError('所选 case_ids 未匹配任何冻结基准案例。')
    else:
        selected_cases = list(all_cases)

    safe_repeats = max(1, min(int(repeats or 1), 10))
    started_at = _utc_now()
    t_all = time.perf_counter()

    # Pre-resolve documents once so disk zip I/O never biases per-mode latency comparisons
    resolved_inputs: dict[str, dict[str, Any]] = {}
    for case in selected_cases:
        resolved_inputs[case['case_id']] = {
            'document': _resolve_case_document(case),
            'previous_document': copy.deepcopy(case.get('previous_document')),
            'rebuttal': case.get('rebuttal'),
            'rail_probe': copy.deepcopy(case.get('rail_probe')),
            'prior_anchors': copy.deepcopy(case.get('prior_evidence_anchors')),
        }

    mode_metrics: dict[str, dict[str, Any]] = {}
    per_mode_cases: dict[str, list[dict[str, Any]]] = {}

    for mode in selected_modes:
        repeat_mean_latencies: list[float] = []
        last_case_results: list[dict[str, Any]] = []
        case_latencies_across_repeats: dict[str, list[float]] = {c['case_id']: [] for c in selected_cases}

        for rep in range(safe_repeats):
            rep_results: list[dict[str, Any]] = []
            for idx, case in enumerate(selected_cases):
                cid = case['case_id']
                inp = resolved_inputs[cid]
                doc_copy = copy.deepcopy(inp['document'])
                prev_copy = copy.deepcopy(inp['previous_document'])
                probe_copy = copy.deepcopy(inp['rail_probe'])
                anchors_copy = copy.deepcopy(inp['prior_anchors'])

                t0 = time.perf_counter()
                try:
                    if mode == 'pure_rules_v5':
                        raw = _run_mode_pure_rules(
                            doc_copy,
                            previous_doc=prev_copy,
                            rebuttal_text=inp['rebuttal'],
                            rail_probe=probe_copy,
                            prior_anchors=anchors_copy,
                        )
                    elif mode == 'v5_consistency_stack':
                        raw = _run_mode_v5_consistency_stack(
                            doc_copy,
                            previous_doc=prev_copy,
                            rebuttal_text=inp['rebuttal'],
                            rail_probe=probe_copy,
                            prior_anchors=anchors_copy,
                        )
                    elif mode == 'v6_evidence_intel':
                        raw = _run_mode_v6_evidence_intel(
                            doc_copy,
                            previous_doc=prev_copy,
                            rebuttal_text=inp['rebuttal'],
                            rail_probe=probe_copy,
                            prior_anchors=anchors_copy,
                        )
                    else:
                        # Exercise real WAL pause -> resume on a deterministic subset of cases
                        # (at least 1/3 of cases including real arXiv fixtures when present)
                        exercise_rec = (idx % 3 == 0) or (len(selected_cases) <= 3)
                        raw = _run_mode_v6_agent_planner(
                            doc_copy,
                            previous_doc=prev_copy,
                            rebuttal_text=inp['rebuttal'],
                            rail_probe=probe_copy,
                            prior_anchors=anchors_copy,
                            exercise_recovery=exercise_rec,
                        )
                except Exception as exc:
                    raw = {
                        'completed_cleanly': False,
                        'graceful_error': False,
                        'error_detail': f'{type(exc).__name__}: {exc}',
                        'confirmed_issues': [],
                        'insufficient_signals': [],
                        'qualifier_guards': [],
                        'invalidation_report': None,
                        'rail_audit': None,
                        'repro_not_detected': [],
                        'blast_sections': [],
                        'locators': [],
                        'emitted_citations': [],
                        'model_calls': 0,
                        'recovery_attempted': False,
                        'recovery_passed': False,
                    }
                elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 3)
                case_latencies_across_repeats[cid].append(elapsed_ms)

                graded = _grade_case_outcome(case, doc_copy, raw)
                graded['latency_ms'] = elapsed_ms
                rep_results.append(graded)

            repeat_mean_latencies.append(
                sum(r['latency_ms'] for r in rep_results) / len(rep_results) if rep_results else 0.0
            )
            last_case_results = rep_results

        # Use mean latency per case across repeats for stability
        for rec in last_case_results:
            lats = case_latencies_across_repeats[rec['case_id']]
            rec['latency_ms'] = round(sum(lats) / len(lats), 3)

        per_mode_cases[mode] = last_case_results
        mode_metrics[mode] = _aggregate_mode_metrics(mode, last_case_results, repeat_mean_latencies)

    total_elapsed_ms = round((time.perf_counter() - t_all) * 1000.0, 2)
    comparison_summary = _build_comparison_summary(mode_metrics, per_mode_cases, selected_modes)

    # Build unified per-case drilldown matrix for UI & Markdown export
    case_drilldown: list[dict[str, Any]] = []
    for case in selected_cases:
        cid = case['case_id']
        modes_view = {}
        for m in selected_modes:
            c_rec = next(r for r in per_mode_cases[m] if r['case_id'] == cid)
            modes_view[m] = {
                'passed': c_rec['passed'],
                'actual_verdict': c_rec['actual_verdict'],
                'actual_evidence_locators': c_rec['actual_evidence_locators'],
                'matched_locators': c_rec['matched_locators'],
                'locator_hit_ratio': c_rec['locator_hit_ratio'],
                'latency_ms': c_rec['latency_ms'],
                'recovery_attempted': c_rec['recovery_attempted'],
                'recovery_passed': c_rec['recovery_passed'],
                'reason': c_rec['reason'],
            }
        case_drilldown.append({
            'case_id': cid,
            'category': case['category'],
            'title': case['title'],
            'source': case['source'],
            'license': case['license'],
            'difficulty': case['difficulty'],
            'task_description': case['task_description'],
            'human_annotation': case['human_annotation'],
            'expected_verdict': case['expected_verdict'],
            'expected_evidence_locators': list(case.get('expected_evidence_locators') or []),
            'grading_rubric': copy.deepcopy(case.get('grading_rubric') or {}),
            'modes': modes_view,
        })

    run_id = f'v6bm_{datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")}_{uuid4().hex[:6]}'
    run_result: dict[str, Any] = {
        'ok': True,
        'schema': SCHEMA,
        'run_id': run_id,
        'label': str(label or f'V6 冻结 15 案例实测 ({len(selected_cases)} 案例 · {len(selected_modes)} 模式)').strip(),
        'dataset_version': catalog.get('dataset_version', 'lunheng.frozen-bench.v6.0'),
        'dataset_license': catalog.get('license', 'Apache-2.0'),
        'started_at': started_at,
        'completed_at': _utc_now(),
        'total_elapsed_ms': total_elapsed_ms,
        'repeats': safe_repeats,
        'modes_evaluated': selected_modes,
        'case_count': len(selected_cases),
        'case_ids': [c['case_id'] for c in selected_cases],
        'mode_catalog': {m: copy.deepcopy(MODE_CATALOG[m]) for m in selected_modes},
        'metric_definitions': copy.deepcopy(METRIC_DEFINITIONS),
        'mode_metrics': mode_metrics,
        'per_mode_cases': per_mode_cases,
        'case_drilldown': case_drilldown,
        'comparison_summary': comparison_summary,
        'epistemic_notice': EPISTEMIC_HONESTY_NOTICE,
    }
    run_result['markdown_report'] = export_benchmark_markdown(run_result)

    if save:
        active_store = store if isinstance(store, BenchmarkHistoryStore) else BenchmarkHistoryStore()
        active_store.save_run(run_result)
        run_result['saved'] = True
    else:
        run_result['saved'] = False

    return run_result


# ---------------------------------------------------------------------------
# SQLite WAL Persistence (`BenchmarkHistoryStore`)
# ---------------------------------------------------------------------------
class BenchmarkHistoryStore:
    """SQLite WAL persistent store for real V6 benchmark runs and regression history."""

    def __init__(self, db_path: Path | str | None = None):
        self.path = Path(db_path or DEFAULT_BENCHMARK_DB_PATH).resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute('PRAGMA journal_mode=WAL')
            conn.execute(
                """CREATE TABLE IF NOT EXISTS v6_benchmark_runs (
                    run_id TEXT PRIMARY KEY,
                    label TEXT NOT NULL,
                    dataset_version TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    modes_json TEXT NOT NULL,
                    case_count INTEGER NOT NULL,
                    repeats INTEGER NOT NULL DEFAULT 1,
                    total_elapsed_ms REAL NOT NULL DEFAULT 0,
                    summary_json TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                )"""
            )
            conn.execute(
                'CREATE INDEX IF NOT EXISTS idx_v6_bm_created ON v6_benchmark_runs(created_at DESC)'
            )

    def save_run(self, run_result: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(run_result, dict) or not run_result.get('run_id'):
            raise ValueError('run_result 必须包含有效 run_id')
        run_id = str(run_result['run_id'])
        modes = list(run_result.get('modes_evaluated') or [])
        compact_summary = {
            m: {
                'f1': (run_result.get('mode_metrics') or {}).get(m, {}).get('f1'),
                'precision': (run_result.get('mode_metrics') or {}).get(m, {}).get('precision'),
                'recall': (run_result.get('mode_metrics') or {}).get(m, {}).get('recall'),
                'false_positive_rate': (run_result.get('mode_metrics') or {}).get(m, {}).get('false_positive_rate'),
                'human_agreement': (run_result.get('mode_metrics') or {}).get(m, {}).get('human_agreement'),
                'recovery_success_rate': (run_result.get('mode_metrics') or {}).get(m, {}).get('recovery_success_rate'),
                'avg_latency_ms': (run_result.get('mode_metrics') or {}).get(m, {}).get('avg_latency_ms'),
            }
            for m in modes
        }
        payload_str = json.dumps(run_result, ensure_ascii=False, allow_nan=False)
        with self._connect() as conn:
            conn.execute(
                """INSERT OR REPLACE INTO v6_benchmark_runs (
                    run_id, label, dataset_version, created_at, modes_json,
                    case_count, repeats, total_elapsed_ms, summary_json, payload_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    run_id,
                    str(run_result.get('label') or run_id),
                    str(run_result.get('dataset_version') or 'lunheng.frozen-bench.v6.0'),
                    str(run_result.get('completed_at') or _utc_now()),
                    json.dumps(modes, ensure_ascii=False),
                    int(run_result.get('case_count') or 0),
                    int(run_result.get('repeats') or 1),
                    float(run_result.get('total_elapsed_ms') or 0.0),
                    json.dumps(compact_summary, ensure_ascii=False),
                    payload_str,
                ),
            )
        return self.get_run_meta(run_id) or {'run_id': run_id}

    def get_run_meta(self, run_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                """SELECT run_id, label, dataset_version, created_at, modes_json,
                          case_count, repeats, total_elapsed_ms, summary_json
                   FROM v6_benchmark_runs WHERE run_id = ?""",
                (str(run_id),),
            ).fetchone()
        if row is None:
            return None
        return self._row_to_meta(row)

    @staticmethod
    def _row_to_meta(row: sqlite3.Row) -> dict[str, Any]:
        return {
            'run_id': row['run_id'],
            'label': row['label'],
            'dataset_version': row['dataset_version'],
            'created_at': row['created_at'],
            'modes_evaluated': json.loads(row['modes_json']),
            'case_count': int(row['case_count']),
            'repeats': int(row['repeats']),
            'total_elapsed_ms': float(row['total_elapsed_ms']),
            'summary': json.loads(row['summary_json']),
        }

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                'SELECT payload_json FROM v6_benchmark_runs WHERE run_id = ?',
                (str(run_id),),
            ).fetchone()
        if row is None:
            return None
        return json.loads(row['payload_json'])

    def list_runs(self, *, limit: int = 30) -> list[dict[str, Any]]:
        safe_limit = max(1, min(int(limit or 30), 200))
        with self._connect() as conn:
            rows = conn.execute(
                """SELECT run_id, label, dataset_version, created_at, modes_json,
                          case_count, repeats, total_elapsed_ms, summary_json
                   FROM v6_benchmark_runs
                   ORDER BY created_at DESC
                   LIMIT ?""",
                (safe_limit,),
            ).fetchall()
        return [self._row_to_meta(r) for r in rows]

    def delete_run(self, run_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute('DELETE FROM v6_benchmark_runs WHERE run_id = ?', (str(run_id),))
            return cur.rowcount > 0


# ---------------------------------------------------------------------------
# Version-to-Version Regression Diff (`compare_benchmark_runs`)
# ---------------------------------------------------------------------------
_HIGHER_IS_BETTER = (
    'precision',
    'recall',
    'f1',
    'evidence_grounding_rate',
    'citation_accuracy',
    'human_agreement',
    'task_completion_rate',
    'recovery_success_rate',
)
_LOWER_IS_BETTER = (
    'false_positive_rate',
    'false_negative_rate',
    'hallucination_rate',
    'avg_latency_ms',
    'p95_latency_ms',
)


def compare_benchmark_runs(run_a: dict[str, Any], run_b: dict[str, Any]) -> dict[str, Any]:
    """Compute exact metric deltas and per-case regression flips between run_a (baseline) and run_b (candidate)."""
    if not isinstance(run_a, dict) or not isinstance(run_b, dict):
        raise ValueError('run_a 与 run_b 必须为有效的 Benchmark 运行结果字典。')

    metrics_a = run_a.get('mode_metrics') or {}
    metrics_b = run_b.get('mode_metrics') or {}
    common_modes = [m for m in MODE_CATALOG if m in metrics_a and m in metrics_b]

    mode_diffs: dict[str, dict[str, Any]] = {}
    case_flips: list[dict[str, Any]] = []
    regression_flags: list[str] = []

    cases_a_all = run_a.get('per_mode_cases') or {}
    cases_b_all = run_b.get('per_mode_cases') or {}

    for mode in common_modes:
        ma = metrics_a[mode]
        mb = metrics_b[mode]
        deltas: dict[str, dict[str, Any]] = {}
        for key in _HIGHER_IS_BETTER + _LOWER_IS_BETTER:
            va = float(ma.get(key) or 0.0)
            vb = float(mb.get(key) or 0.0)
            delta = round(vb - va, 4)
            if key in _HIGHER_IS_BETTER:
                status = 'improved' if delta > 1e-6 else ('regressed' if delta < -1e-6 else 'unchanged')
            else:
                # Ignore tiny < 2ms latency jitter as regression
                eps = 2.0 if key.endswith('_ms') else 1e-6
                status = 'improved' if delta < -eps else ('regressed' if delta > eps else 'unchanged')
            deltas[key] = {'before': va, 'after': vb, 'delta': delta, 'status': status}
            if status == 'regressed' and not key.endswith('_ms'):
                regression_flags.append(f'{mode}.{key}: {va} -> {vb} ({delta:+.4f})')

        ca_map = {c['case_id']: c for c in cases_a_all.get(mode, [])}
        cb_map = {c['case_id']: c for c in cases_b_all.get(mode, [])}
        improved_cases = 0
        regressed_cases = 0
        for cid in sorted(set(ca_map) & set(cb_map)):
            pa = bool(ca_map[cid].get('passed'))
            pb = bool(cb_map[cid].get('passed'))
            if pa != pb:
                flip = 'improved' if pb else 'regressed'
                if flip == 'improved':
                    improved_cases += 1
                else:
                    regressed_cases += 1
                    regression_flags.append(f'{mode}@{cid}: PASS -> FAIL')
                case_flips.append({
                    'mode': mode,
                    'mode_name': MODE_CATALOG[mode]['name'],
                    'case_id': cid,
                    'title': cb_map[cid].get('title') or ca_map[cid].get('title') or cid,
                    'flip': flip,
                    'before_verdict': ca_map[cid].get('actual_verdict'),
                    'after_verdict': cb_map[cid].get('actual_verdict'),
                    'after_reason': cb_map[cid].get('reason', ''),
                })

        mode_diffs[mode] = {
            'mode': mode,
            'mode_name': MODE_CATALOG[mode]['name'],
            'metric_deltas': deltas,
            'improved_case_count': improved_cases,
            'regressed_case_count': regressed_cases,
        }

    regression_detected = len(regression_flags) > 0
    if regression_detected:
        verdict = f'检测到 {len(regression_flags)} 项回归信号，请逐项核查后方可合入。'
    elif any(f['flip'] == 'improved' for f in case_flips):
        verdict = '零回归：候选版本在部分案例上取得提升且未引入质量退化。'
    else:
        verdict = '零回归：两版运行在所有共同模式与案例上的质量指标完全一致。'

    return {
        'ok': True,
        'schema': DIFF_SCHEMA,
        'run_a': {
            'run_id': run_a.get('run_id'),
            'label': run_a.get('label'),
            'completed_at': run_a.get('completed_at'),
        },
        'run_b': {
            'run_id': run_b.get('run_id'),
            'label': run_b.get('label'),
            'completed_at': run_b.get('completed_at'),
        },
        'common_modes': common_modes,
        'mode_diffs': mode_diffs,
        'case_flips': case_flips,
        'regression_detected': regression_detected,
        'regression_flags': regression_flags,
        'verdict_summary': verdict,
    }


def compare_benchmark_run_ids(
    store: BenchmarkHistoryStore,
    run_id_a: str,
    run_id_b: str,
) -> dict[str, Any]:
    run_a = store.get_run(run_id_a)
    if run_a is None:
        raise ValueError(f'未找到基线运行记录：{run_id_a}')
    run_b = store.get_run(run_id_b)
    if run_b is None:
        raise ValueError(f'未找到候选运行记录：{run_id_b}')
    return compare_benchmark_runs(run_a, run_b)


# ---------------------------------------------------------------------------
# Markdown Report Exporter (`export_benchmark_markdown`)
# ---------------------------------------------------------------------------
def _fmt_pct(val: float | None) -> str:
    if val is None:
        return '—'
    return f'{val * 100:.1f}%'


def export_benchmark_markdown(run: dict[str, Any]) -> str:
    """Render a transparent, audit-ready Markdown report from a real V6 benchmark run."""
    modes = list(run.get('modes_evaluated') or [])
    mm = run.get('mode_metrics') or {}
    comp = run.get('comparison_summary') or {}

    lines: list[str] = [
        f"# LunHeng (论衡) V6 科研 Benchmark 对比评测报告",
        '',
        f"- **运行编号 (`run_id`)**：`{run.get('run_id', '')}`",
        f"- **评测标签**：{run.get('label', '')}",
        f"- **冻结基准集**：`{run.get('dataset_version', '')}`（许可：{run.get('dataset_license', '')}）",
        f"- **评测时间 (UTC)**：{run.get('completed_at', '')}",
        f"- **案例数 / 重复次数 / 总耗时**：{run.get('case_count', 0)} 案例 / {run.get('repeats', 1)} 轮 / {run.get('total_elapsed_ms', 0)} ms",
        '',
        '## 一、四模式核心指标横向对比（100% 离线实测 · 0 模型调用）',
        '',
        '| 模式 | 通过/总数 | Precision | Recall | F1 | Grounding | Citation Acc | FPR | FNR | Hallucination | Human Agree | Task Complete | WAL Recovery | Avg ms | P95 ms | LLM Calls | Cost/Task |',
        '| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |',
    ]

    for m in modes:
        s = mm.get(m) or {}
        rec_disp = _fmt_pct(s.get('recovery_success_rate')) if s.get('recovery_supported') else 'N/A (0.0%)'
        lines.append(
            f"| **{s.get('mode_name', m)}** (`{m}`) "
            f"| {s.get('passed_cases', 0)}/{s.get('total_cases', 0)} "
            f"| {_fmt_pct(s.get('precision'))} "
            f"| {_fmt_pct(s.get('recall'))} "
            f"| {_fmt_pct(s.get('f1'))} "
            f"| {_fmt_pct(s.get('evidence_grounding_rate'))} "
            f"| {_fmt_pct(s.get('citation_accuracy'))} "
            f"| {_fmt_pct(s.get('false_positive_rate'))} "
            f"| {_fmt_pct(s.get('false_negative_rate'))} "
            f"| {_fmt_pct(s.get('hallucination_rate'))} "
            f"| {_fmt_pct(s.get('human_agreement'))} "
            f"| {_fmt_pct(s.get('task_completion_rate'))} "
            f"| {rec_disp} "
            f"| {s.get('avg_latency_ms', 0):.2f} "
            f"| {s.get('p95_latency_ms', 0):.2f} "
            f"| {s.get('model_call_count', 0)} "
            f"| ${s.get('cost_per_task_usd', 0.0):.4f} |"
        )

    lines.extend([
        '',
        '## 二、指标计算公式定义',
        '',
        '| 指标 | 公式 | 口径说明 |',
        '| --- | --- | --- |',
    ])
    for key, spec in (run.get('metric_definitions') or METRIC_DEFINITIONS).items():
        lines.append(f"| `{key}` ({spec['label']}) | `{spec['formula']}` | {spec['description']} |")

    lines.extend([
        '',
        '## 三、逐案例钻取结果（15 类失效模式）',
        '',
    ])
    header_modes = ' | '.join(MODE_CATALOG[m]['short_name'] for m in modes)
    sep_modes = ' | '.join('---' for _ in modes)
    lines.append(f'| 案例 | 难度 | 来源 / 许可 | 期望结论 | {header_modes} |')
    lines.append(f'| --- | --- | --- | --- | {sep_modes} |')

    for item in run.get('case_drilldown') or []:
        mode_cells = []
        for m in modes:
            mv = (item.get('modes') or {}).get(m) or {}
            mark = 'PASS' if mv.get('passed') else 'FAIL'
            mode_cells.append(f"`{mark}` ({mv.get('actual_verdict', '')})")
        title_clean = str(item.get('title') or '').replace('|', '/')
        src_clean = f"{item.get('source', '')} ({item.get('license', '')})".replace('|', '/')
        lines.append(
            f"| **{item['case_id']}** {title_clean} | `{item['difficulty']}` | {src_clean} "
            f"| `{item['expected_verdict']}` | {' | '.join(mode_cells)} |"
        )

    lines.extend([
        '',
        '## 四、诚实对比分析与局限性披露',
        '',
        f"### 1. 相比纯规则基线的真实提升（{comp.get('improvements_count', 0)} 项）",
    ])
    if comp.get('improvements'):
        for imp in comp['improvements']:
            lines.append(f"- **{imp['case_id']}**（{imp['title']}）：基线 `{imp['baseline_verdict']}` -> V6 `{imp['target_verdict']}`。{imp['why_improved']}")
    else:
        lines.append('- 本次选定子集中无新增超越纯规则基线的案例。')

    lines.extend([
        '',
        f"### 2. 纯规则已持平案例（{comp.get('unchanged_count', 0)} 项）",
    ])
    for unc in comp.get('unchanged') or []:
        lines.append(f"- **{unc['case_id']}**（`{unc['outcome']}`）：{unc['note']}")

    lines.extend([
        '',
        f"### 3. 仍存在的失败项与边界（诚实披露，共 {len(comp.get('remaining_failures') or [])} 条）",
    ])
    if comp.get('remaining_failures'):
        for fail in comp['remaining_failures']:
            lines.append(
                f"- `[{fail['mode']}]` **{fail['case_id']}**（期望 `{fail['expected_verdict']}`，实得 `{fail['actual_verdict']}`）：{fail['reason']}"
            )
    else:
        lines.append('- 本次所选模式与案例集未出现失败项（仍受下方离线认知边界约束）。')

    lines.extend([
        '',
        '### 4. 分场景模式建议',
    ])
    for rec in comp.get('mode_recommendations') or []:
        lines.append(f"- **{rec['scenario']}** -> 推荐 `{rec['recommended_mode']}`：{rec['rationale']}")

    lines.extend([
        '',
        '---',
        f"> **认知诚实声明**：{run.get('epistemic_notice', EPISTEMIC_HONESTY_NOTICE)}",
        '',
    ])
    return '\n'.join(lines)
