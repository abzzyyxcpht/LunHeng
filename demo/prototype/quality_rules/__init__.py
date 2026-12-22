# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Extensible Versioned 5-Discipline Scientific Quality Rule Architecture (V8 Direction D).

Provides:
  - Dynamic loading of 5 built-in discipline rule packs (`biomedical`, `clinical`,
    `engineering_cs`, `physical_chem_materials`, `social_psych`) plus custom/extended
    discipline registration.
  - Strict 14-field rule schema validation (+ `enabled` and `status`).
  - Persistent SQLite WAL store (`demo/.local/v8_quality_rules.sqlite3`, overridable
    `db_path` for isolated tests) with rule enable/disable, full version history
    (`list_rule_versions`), conflict detection (`detect_rule_conflicts`), execution
    audit logging (`record_rule_execution`), and strict Candidate Rule Governance:
      * `submit_candidate_rule(..., origin='model_proposed'|'author_proposed')`
        ALWAYS stages rules in `status='candidate'` (`enabled=False`), NEVER
        auto-active in production.
      * `run_candidate_regression_tests(candidate_id)` executes every rule test case
        through the real deterministic evaluator and checks discipline conflicts.
      * `approve_candidate_rule(candidate_id, reviewer='author')` enforces BOTH
        `reviewer == 'author'` AND `regression_passed == True`.
"""
from __future__ import annotations

from contextlib import contextmanager
import copy
from datetime import datetime, timezone
import importlib
import json
from pathlib import Path
import re
import sqlite3
import threading
from typing import Any
from uuid import uuid4

SCHEMA_QUALITY_RULES = 'lunheng.quality-rules.v8'
DEFAULT_RULES_DB_PATH = Path(__file__).resolve().parents[2] / '.local' / 'v8_quality_rules.sqlite3'

BUILTIN_DISCIPLINE_MODULES: tuple[str, ...] = (
    'biomedical',
    'clinical',
    'engineering_cs',
    'physical_chem_materials',
    'social_psych',
)

VALID_STUDY_TYPES: tuple[str, ...] = (
    'rct',
    'observational',
    'experimental_bench',
    'ml_benchmark',
    'materials_synthesis',
    'survey_psych',
    'meta_analysis',
    'unknown',
)

VALID_RISK_LEVELS: tuple[str, ...] = ('high', 'medium', 'low')
VALID_RULE_STATUSES: tuple[str, ...] = ('active', 'disabled', 'candidate', 'rejected')
VALID_CANDIDATE_ORIGINS: tuple[str, ...] = ('model_proposed', 'author_proposed')
VALID_EVALUATION_MODES: tuple[str, ...] = ('presence_audit', 'prohibition_guard', 'leakage_check')

REQUIRED_RULE_FIELDS: tuple[str, ...] = (
    'rule_id',
    'discipline',
    'version',
    'applicable_study_types',
    'trigger_condition',
    'required_evidence',
    'evaluation_logic',
    'risk_level',
    'evidence_sufficiency_requirement',
    'exceptions',
    'source_basis',
    'test_cases',
    'updated_at',
    'requires_human_confirmation',
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _clean_text(text: Any) -> str:
    return re.sub(r'\s+', ' ', str(text or '')).strip()


def _excerpt(text: Any, limit: int = 220) -> str:
    cleaned = _clean_text(text)
    return cleaned if len(cleaned) <= limit else cleaned[: limit - 1].rstrip() + '…'


def _parse_version_tuple(version: str) -> tuple[int, ...]:
    nums = re.findall(r'\d+', str(version or '0'))
    return tuple(int(n) for n in nums) if nums else (0,)


def _normalize_pattern_tokens(patterns: list[str]) -> set[str]:
    tokens: set[str] = set()
    for pat in patterns:
        raw = str(pat or '')
        for tok in re.findall(r'[a-zA-Z]{3,}|[\u4e00-\u9fff]{2,}', raw.lower()):
            if tok not in {'the', 'and', 'for', 'with', 'was', 'were', 'from', 'that', 'this', 'not', 'only', 'any'}:
                tokens.add(tok)
    return tokens


def load_builtin_discipline_packs() -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    """Dynamically import all 5 built-in discipline packs and validate every rule."""
    disciplines: dict[str, dict[str, Any]] = {}
    all_rules: list[dict[str, Any]] = []
    for mod_name in BUILTIN_DISCIPLINE_MODULES:
        mod = importlib.import_module(f'{__name__}.{mod_name}')
        meta = copy.deepcopy(getattr(mod, 'DISCIPLINE_META'))
        rules = copy.deepcopy(getattr(mod, 'RULES'))
        disc_id = str(meta['discipline_id']).strip()
        disciplines[disc_id] = meta
        for rule in rules:
            validate_rule_schema(rule)
            all_rules.append(rule)
    return disciplines, all_rules


def validate_rule_schema(rule: dict[str, Any]) -> dict[str, Any]:
    """Validate that a rule carries all 14 mandatory schema fields plus enabled/status."""
    if not isinstance(rule, dict):
        raise ValueError('Rule must be a dictionary.')
    missing = [f for f in REQUIRED_RULE_FIELDS if f not in rule]
    if missing:
        raise ValueError(f'Rule missing mandatory fields: {", ".join(missing)}')

    rule_id = str(rule.get('rule_id') or '').strip()
    if not rule_id or not re.match(r'^[A-Za-z0-9_.-]{3,64}$', rule_id):
        raise ValueError(f'Invalid rule_id: {rule_id!r}')

    discipline = str(rule.get('discipline') or '').strip()
    if not discipline or not re.match(r'^[a-z][a-z0-9_]{1,48}$', discipline):
        raise ValueError(f'Invalid discipline identifier: {discipline!r}')

    version = str(rule.get('version') or '').strip()
    if not version:
        raise ValueError('Rule version must be a non-empty string.')

    applicable = rule.get('applicable_study_types')
    if not isinstance(applicable, list) or not applicable:
        raise ValueError(f'Rule {rule_id}: applicable_study_types must be a non-empty list.')
    for st in applicable:
        if st != '*' and st not in VALID_STUDY_TYPES:
            raise ValueError(f'Rule {rule_id}: invalid study_type {st!r}')

    trig = rule.get('trigger_condition')
    if not isinstance(trig, dict):
        raise ValueError(f'Rule {rule_id}: trigger_condition must be a dict.')

    req_ev = rule.get('required_evidence')
    if not isinstance(req_ev, list) or not req_ev:
        raise ValueError(f'Rule {rule_id}: required_evidence must be a non-empty list.')

    logic = rule.get('evaluation_logic')
    if not isinstance(logic, dict):
        raise ValueError(f'Rule {rule_id}: evaluation_logic must be a dict.')
    mode = str(logic.get('mode') or 'presence_audit')
    if mode not in VALID_EVALUATION_MODES:
        raise ValueError(f'Rule {rule_id}: invalid evaluation_logic.mode {mode!r}')

    # Verify every regex pattern compiles cleanly
    for key in ('any_patterns', 'exclude_patterns'):
        for pat in _as_list(trig.get(key)):
            re.compile(str(pat), re.I | re.S)
    for key in ('satisfy_patterns', 'partial_patterns', 'violation_patterns', 'negation_patterns'):
        for pat in _as_list(logic.get(key)):
            re.compile(str(pat), re.I | re.S)
    for grp in _as_list(logic.get('satisfy_all_groups')):
        for pat in _as_list(grp):
            re.compile(str(pat), re.I | re.S)

    risk_level = str(rule.get('risk_level') or '').strip().lower()
    if risk_level not in VALID_RISK_LEVELS:
        raise ValueError(f'Rule {rule_id}: risk_level must be in {VALID_RISK_LEVELS}, got {risk_level!r}')

    if not str(rule.get('evidence_sufficiency_requirement') or '').strip():
        raise ValueError(f'Rule {rule_id}: evidence_sufficiency_requirement must be non-empty.')

    if not isinstance(rule.get('exceptions'), list):
        raise ValueError(f'Rule {rule_id}: exceptions must be a list.')

    if not str(rule.get('source_basis') or '').strip():
        raise ValueError(f'Rule {rule_id}: source_basis must be non-empty.')

    if not isinstance(rule.get('test_cases'), list):
        raise ValueError(f'Rule {rule_id}: test_cases must be a list.')

    if not str(rule.get('updated_at') or '').strip():
        raise ValueError(f'Rule {rule_id}: updated_at must be a non-empty ISO string.')

    if not isinstance(rule.get('requires_human_confirmation'), bool):
        raise ValueError(f'Rule {rule_id}: requires_human_confirmation must be a bool.')

    normalized = copy.deepcopy(rule)
    normalized['rule_id'] = rule_id
    normalized['discipline'] = discipline
    normalized['version'] = version
    normalized['risk_level'] = risk_level
    status = str(normalized.get('status') or 'active').strip().lower()
    if status not in VALID_RULE_STATUSES:
        raise ValueError(f'Rule {rule_id}: status must be in {VALID_RULE_STATUSES}, got {status!r}')
    normalized['status'] = status
    normalized['enabled'] = bool(normalized.get('enabled', status == 'active'))
    normalized.setdefault('title_zh', rule_id)
    normalized.setdefault('title_en', rule_id)
    normalized.setdefault('remediation_hint', '请结合对应学科报告规范核对并补充相关方法或证据细节。')
    normalized.setdefault('quality_dimensions', ['method_transparency'])
    return normalized


# ===========================================================================
# Shared Deterministic Single-Rule Evaluator
# ===========================================================================

def _extract_doc_paragraphs(document: dict[str, Any]) -> list[dict[str, Any]]:
    manuscript = _as_dict(document.get('manuscript'))
    out: list[dict[str, Any]] = []
    for p in _as_list(manuscript.get('paragraphs')):
        if isinstance(p, dict) and isinstance(p.get('id'), str) and p['id'].strip():
            out.append(p)
    return out


def _build_indexed_text(paragraphs: list[dict[str, Any]]) -> tuple[str, list[tuple[int, int, str, str]]]:
    """Concatenate prose paragraphs while preserving exact (start, end, pid, text) spans."""
    parts: list[str] = []
    spans: list[tuple[int, int, str, str]] = []
    cursor = 0
    for p in paragraphs:
        if p.get('kind') in ('heading', 'reference', 'code'):
            continue
        pid = p['id']
        txt = _clean_text(p.get('text', ''))
        if not txt:
            continue
        start = cursor
        end = start + len(txt)
        parts.append(txt)
        spans.append((start, end, pid, txt))
        cursor = end + 1  # single space separator
    return ' '.join(parts), spans


def _locators_for_span(start: int, end: int, spans: list[tuple[int, int, str, str]]) -> tuple[list[str], str]:
    pids: list[str] = []
    texts: list[str] = []
    for s, e, pid, txt in spans:
        if e >= start and s <= end:
            if pid not in pids:
                pids.append(pid)
                texts.append(txt)
    return pids, _excerpt(' '.join(texts), 220)


def _match_any(patterns: list[str], text: str) -> re.Match[str] | None:
    for pat in patterns:
        m = re.search(str(pat), text, re.I | re.S)
        if m:
            return m
    return None


def _is_rule_applicable(rule: dict[str, Any], study_type: str, full_text: str) -> tuple[bool, str]:
    applicable_types = _as_list(rule.get('applicable_study_types'))
    if '*' not in applicable_types and study_type not in applicable_types:
        # Check if explicit exception provides a rich domain reason
        for exc in _as_list(rule.get('exceptions')):
            if isinstance(exc, dict) and study_type in _as_list(exc.get('study_types')):
                return False, str(exc.get('reason') or f'研究类型 {study_type} 属于规则豁免范围。')
        return False, f'当前研究类型 ({study_type}) 不在规则适用范围 ({", ".join(applicable_types)}) 内，判定为不适用（not_applicable）。'

    for exc in _as_list(rule.get('exceptions')):
        if isinstance(exc, dict):
            if study_type in _as_list(exc.get('study_types')):
                return False, str(exc.get('reason') or f'研究类型 {study_type} 命中规则例外条款。')
            exc_pat = exc.get('pattern')
            if exc_pat and re.search(str(exc_pat), full_text, re.I | re.S):
                return False, str(exc.get('reason') or '命中规则例外条件。')
    return True, ''


def evaluate_rule_on_document(
    rule: dict[str, Any],
    document: dict[str, Any],
    *,
    study_type: str = 'unknown',
    para_sections: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Deterministically evaluate a single versioned rule on a manuscript document.

    Enforces strict epistemic honesty:
      - Inapplicable study types return `status='not_applicable'` (zero penalty).
      - Unmatched conditional triggers return `status='not_triggered'`.
      - Missing disclosure returns `status='not_reported'` (or `'unverifiable'`),
        NEVER asserting the author failed to perform the step.
    """
    paragraphs = _extract_doc_paragraphs(document)
    prose_paras = [p for p in paragraphs if p.get('kind') not in ('heading', 'reference', 'code')]
    full_text, spans = _build_indexed_text(paragraphs)
    title_text = _clean_text(_as_dict(document.get('manuscript')).get('title', ''))
    trigger_text = f'{title_text} {full_text}'.strip()
    sec_map = para_sections or {}

    base_out: dict[str, Any] = {
        'rule_id': rule['rule_id'],
        'discipline': rule['discipline'],
        'version': rule['version'],
        'title_zh': rule.get('title_zh', rule['rule_id']),
        'title_en': rule.get('title_en', rule['rule_id']),
        'risk_level': rule['risk_level'],
        'source_basis': rule['source_basis'],
        'quality_dimensions': list(_as_list(rule.get('quality_dimensions')) or ['method_transparency']),
        'requires_human_confirmation': bool(rule['requires_human_confirmation']),
        'remediation_hint': str(rule.get('remediation_hint') or ''),
        'evidence_sufficiency_requirement': str(rule.get('evidence_sufficiency_requirement') or ''),
        'applicable': False,
        'triggered': False,
        'status': 'not_applicable',
        'epistemic_class': 'B_context_supported_method_concern',
        'evidence_locators': [],
        'verbatim_quotes': [],
        'rationale': '',
        'honesty_note': '',
    }

    applicable, reason = _is_rule_applicable(rule, study_type, trigger_text)
    if not applicable:
        base_out['status'] = 'not_applicable'
        base_out['rationale'] = reason
        base_out['honesty_note'] = '该规则不适用于当前研究类型，不计入缺陷或扣分。'
        return base_out

    base_out['applicable'] = True
    trig = _as_dict(rule.get('trigger_condition'))
    exclude_pats = _as_list(trig.get('exclude_patterns'))
    if exclude_pats and _match_any(exclude_pats, trigger_text):
        base_out['status'] = 'not_triggered'
        base_out['rationale'] = '命中规则排除条件，不触发本项审查。'
        return base_out

    always_trig = bool(trig.get('always_when_applicable', True))
    trig_pats = _as_list(trig.get('any_patterns'))
    trigger_quotes: list[dict[str, Any]] = []
    if always_trig:
        triggered = True
    else:
        m_trig = _match_any(trig_pats, trigger_text)
        triggered = m_trig is not None
        if m_trig is not None:
            # Locate trigger paragraph if in prose
            for p in prose_paras:
                pt = _clean_text(p.get('text', ''))
                if _match_any(trig_pats, pt):
                    trigger_quotes.append({'paragraph_id': p['id'], 'quote': _excerpt(pt, 180), 'role': 'trigger'})
                    break

    if not triggered:
        base_out['status'] = 'not_triggered'
        base_out['rationale'] = '当前稿件未出现触发该规则的实验场景关键词，未触发审查。'
        return base_out

    base_out['triggered'] = True
    logic = _as_dict(rule.get('evaluation_logic'))
    mode = str(logic.get('mode') or 'presence_audit')
    satisfy_pats = _as_list(logic.get('satisfy_patterns'))
    partial_pats = _as_list(logic.get('partial_patterns'))
    violation_pats = _as_list(logic.get('violation_patterns'))
    negation_pats = _as_list(logic.get('negation_patterns'))
    absent_status = str(logic.get('absent_status') or 'not_reported')
    if absent_status not in ('not_reported', 'unverifiable'):
        absent_status = 'not_reported'

    # Special deterministic check for data leakage (`leakage_check`)
    if mode == 'leakage_check':
        exp = _as_dict(document.get('experiment'))
        train_ids = {str(x).strip() for x in _as_list(exp.get('train_ids')) if str(x).strip()}
        test_ids = {
            str(r.get('id')).strip()
            for r in _as_list(exp.get('test_rows'))
            if isinstance(r, dict) and str(r.get('id') or '').strip()
        }
        overlap = sorted(train_ids & test_ids)
        if overlap:
            base_out['status'] = 'risk_detected'
            base_out['epistemic_class'] = 'A_deterministic_math'
            base_out['evidence_locators'] = ['experiment.train_ids', 'experiment.test_rows']
            base_out['verbatim_quotes'] = [{
                'paragraph_id': 'experiment.train_ids',
                'quote': f'Deterministic ID overlap between train_ids and test_rows: {", ".join(overlap[:10])} (count={len(overlap)})',
                'role': 'violation',
            }]
            base_out['rationale'] = (
                f'确定性数据泄漏检出：experiment.train_ids 与 experiment.test_rows 存在 {len(overlap)} 个重合样本 ID（{", ".join(overlap[:5])}）。'
            )
            base_out['honesty_note'] = '该项基于结构化样本 ID 集合交集确定性检出（A 类确定性数学事实）。'
            return base_out

    # Per-paragraph violation scan (guarded by same-paragraph negation patterns)
    violation_hits: list[tuple[str, str, str]] = []
    for p in prose_paras:
        pid = p['id']
        pt = _clean_text(p.get('text', ''))
        if not pt:
            continue
        # Skip pure limitation self-acknowledgements for violation guards unless specifically designed otherwise
        sec = sec_map.get(pid, 'body')
        if violation_pats:
            mv = _match_any(violation_pats, pt)
            if mv is not None:
                if negation_pats and _match_any(negation_pats, pt):
                    continue
                if sec == 'limitations' and rule['rule_id'] in ('CLIN-CAUS-007', 'SOC-PREREG-001', 'SOC-POW-002'):
                    continue
                violation_hits.append((pid, mv.group(0), _excerpt(pt, 220)))

    if violation_hits:
        locs = list(dict.fromkeys(pid for pid, _, _ in violation_hits))
        quotes = [{'paragraph_id': pid, 'quote': q, 'matched': m, 'role': 'violation'} for pid, m, q in violation_hits[:4]]
        base_out['status'] = 'risk_detected'
        base_out['evidence_locators'] = locs
        base_out['verbatim_quotes'] = quotes
        base_out['rationale'] = (
            f'在段落 {", ".join(locs)} 检出与规则「{base_out["title_zh"]}」相冲突的表述线索「{violation_hits[0][1]}」。'
        )
        base_out['honesty_note'] = '基于稿件逐字表述与方法学规则检出风险提示，需作者或领域专家人工复核确认，不构成学术不端指控。'
        return base_out

    # For prohibition_guard: if no violation detected, check if positive phrasing exists, else satisfied cleanly
    if mode == 'prohibition_guard':
        m_sat = _match_any(satisfy_pats, full_text) if satisfy_pats else None
        if m_sat is not None:
            locs, q = _locators_for_span(m_sat.start(), m_sat.end(), spans)
            base_out['evidence_locators'] = locs
            base_out['verbatim_quotes'] = [{'paragraph_id': locs[0] if locs else '', 'quote': q, 'role': 'satisfy'}]
        elif trigger_quotes:
            base_out['evidence_locators'] = [tq['paragraph_id'] for tq in trigger_quotes]
            base_out['verbatim_quotes'] = trigger_quotes
        base_out['status'] = 'satisfied'
        base_out['rationale'] = f'未检出违反「{base_out["title_zh"]}」的高风险表述。'
        base_out['honesty_note'] = '仅表明当前文本未命中已定义禁限模式，仍建议作者结合完整实验设计复核。'
        return base_out

    # Presence / leakage hygiene audit: check satisfy_patterns & satisfy_all_groups
    sat_hits: list[tuple[str, str]] = []
    for p in prose_paras:
        pt = _clean_text(p.get('text', ''))
        ms = _match_any(satisfy_pats, pt) if satisfy_pats else None
        if ms is not None:
            sat_hits.append((p['id'], _excerpt(pt, 220)))
    if not sat_hits and satisfy_pats:
        ms_full = _match_any(satisfy_pats, full_text)
        if ms_full is not None:
            locs, q = _locators_for_span(ms_full.start(), ms_full.end(), spans)
            for pid in locs:
                sat_hits.append((pid, q))
    # Cross-section multi-group satisfaction (e.g., power analysis in Methods + WEIRD boundary in Limitations)
    satisfy_groups = _as_list(logic.get('satisfy_all_groups'))
    if not sat_hits and satisfy_groups:
        group_hits: list[tuple[str, str]] = []
        all_groups_matched = True
        for grp in satisfy_groups:
            grp_pats = _as_list(grp)
            mg = _match_any(grp_pats, full_text) if grp_pats else None
            if mg is None:
                all_groups_matched = False
                break
            locs, q = _locators_for_span(mg.start(), mg.end(), spans)
            for pid in locs:
                group_hits.append((pid, q))
        if all_groups_matched and group_hits:
            sat_hits.extend(group_hits)

    if sat_hits:
        locs = list(dict.fromkeys(pid for pid, _ in sat_hits))
        quotes = [{'paragraph_id': pid, 'quote': q, 'role': 'satisfy'} for pid, q in sat_hits[:3]]
        base_out['status'] = 'satisfied'
        base_out['evidence_locators'] = locs
        base_out['verbatim_quotes'] = quotes
        base_out['rationale'] = f'在段落 {", ".join(locs)} 检出满足「{base_out["title_zh"]}」的关键披露信息。'
        base_out['honesty_note'] = '已定位文本披露线索；实际执行质量仍需结合原始记录由人类复核。'
        return base_out

    # Check partial_patterns
    part_hits: list[tuple[str, str]] = []
    for p in prose_paras:
        pt = _clean_text(p.get('text', ''))
        mp = _match_any(partial_pats, pt) if partial_pats else None
        if mp is not None:
            part_hits.append((p['id'], _excerpt(pt, 220)))
    if part_hits:
        locs = list(dict.fromkeys(pid for pid, _ in part_hits))
        quotes = [{'paragraph_id': pid, 'quote': q, 'role': 'partial'} for pid, q in part_hits[:3]]
        base_out['status'] = 'partial'
        base_out['evidence_locators'] = locs
        base_out['verbatim_quotes'] = quotes
        base_out['rationale'] = (
            f'在段落 {", ".join(locs)} 检出与「{base_out["title_zh"]}」相关的部分描述，但仍缺少完整必要要素。'
        )
        base_out['honesty_note'] = '仅说明当前文本披露不完整，不代表作者未执行相关步骤，建议按提示补充细节。'
        return base_out

    # Absent -> honest not_reported or unverifiable
    base_out['status'] = absent_status
    if trigger_quotes:
        base_out['evidence_locators'] = [tq['paragraph_id'] for tq in trigger_quotes]
        base_out['verbatim_quotes'] = trigger_quotes
    base_out['rationale'] = (
        f'当前稿件未报告「{base_out["title_zh"]}」所需披露信息（status={absent_status}）。'
    )
    base_out['honesty_note'] = (
        '未报告（not_reported）仅表示当前审阅文本中未检出相关描述，绝不代表作者未执行该研究步骤；'
        '相关细节可能位于补充材料或原始实验记录中，需作者核实补充。'
    )
    return base_out


# ===========================================================================
# Rule Conflict Detection
# ===========================================================================

def detect_rule_conflicts(
    rules: list[dict[str, Any]],
    *,
    discipline: str | None = None,
) -> list[dict[str, Any]]:
    """Detect conflicts across a set of rules.

    Detects:
      1. `duplicate_rule_id`: two rules share the same `rule_id`.
      2. `contradictory_polarity`: within the same discipline & overlapping study types,
         one rule's `satisfy_patterns` overlap another rule's `violation_patterns` (or
         contradictory `presence_audit` vs `prohibition_guard` over the same evidence tokens).
      3. `contradictory_severity_or_condition`: within the same discipline & overlapping
         study types, two distinct rules share highly overlapping trigger + evaluation
         conditions (Jaccard >= 0.60) with conflicting risk levels or redundant overlap.
    """
    filtered = [
        r for r in rules
        if isinstance(r, dict) and (discipline is None or r.get('discipline') == discipline)
    ]
    conflicts: list[dict[str, Any]] = []

    # 1. Duplicate rule_id
    by_id: dict[str, list[dict[str, Any]]] = {}
    for r in filtered:
        rid = str(r.get('rule_id') or '')
        by_id.setdefault(rid, []).append(r)
    for rid, group in by_id.items():
        if len(group) > 1:
            conflicts.append({
                'conflict_type': 'duplicate_rule_id',
                'severity': 'blocking',
                'rule_ids': [rid],
                'discipline': group[0].get('discipline'),
                'versions': [g.get('version') for g in group],
                'detail': f'发现重复 rule_id={rid}（共 {len(group)} 条定义，版本：{[g.get("version") for g in group]}）。',
            })

    # 2 & 3. Pairwise semantic/condition/severity conflict detection
    for i in range(len(filtered)):
        for j in range(i + 1, len(filtered)):
            a = filtered[i]
            b = filtered[j]
            if a.get('rule_id') == b.get('rule_id'):
                continue
            if a.get('discipline') != b.get('discipline'):
                continue

            st_a = set(_as_list(a.get('applicable_study_types')))
            st_b = set(_as_list(b.get('applicable_study_types')))
            if '*' in st_a:
                st_a = set(VALID_STUDY_TYPES)
            if '*' in st_b:
                st_b = set(VALID_STUDY_TYPES)
            shared_st = sorted(st_a & st_b)
            if not shared_st:
                continue

            la = _as_dict(a.get('evaluation_logic'))
            lb = _as_dict(b.get('evaluation_logic'))
            ta = _as_dict(a.get('trigger_condition'))
            tb = _as_dict(b.get('trigger_condition'))

            sat_a = _normalize_pattern_tokens(_as_list(la.get('satisfy_patterns')))
            vio_a = _normalize_pattern_tokens(_as_list(la.get('violation_patterns')))
            sat_b = _normalize_pattern_tokens(_as_list(lb.get('satisfy_patterns')))
            vio_b = _normalize_pattern_tokens(_as_list(lb.get('violation_patterns')))

            # Contradictory polarity: A's satisfy tokens heavily overlap B's violation tokens (or vice versa)
            cross_ab = sat_a & vio_b
            cross_ba = sat_b & vio_a
            min_sat_vio_a = min(len(sat_a), len(vio_b)) if (sat_a and vio_b) else 0
            min_sat_vio_b = min(len(sat_b), len(vio_a)) if (sat_b and vio_a) else 0
            ratio_ab = (len(cross_ab) / min_sat_vio_a) if min_sat_vio_a else 0.0
            ratio_ba = (len(cross_ba) / min_sat_vio_b) if min_sat_vio_b else 0.0

            if (len(cross_ab) >= 2 and ratio_ab >= 0.5) or (len(cross_ba) >= 2 and ratio_ba >= 0.5):
                overlap_tokens = sorted(cross_ab | cross_ba)[:8]
                conflicts.append({
                    'conflict_type': 'contradictory_polarity',
                    'severity': 'blocking',
                    'rule_ids': [a['rule_id'], b['rule_id']],
                    'discipline': a['discipline'],
                    'shared_study_types': shared_st,
                    'overlapping_tokens': overlap_tokens,
                    'detail': (
                        f'规则 {a["rule_id"]} 与 {b["rule_id"]} 在研究类型 {shared_st} 下存在极性冲突：'
                        f'一方的满足模式与另一方的违规模式高度重合（关键词：{", ".join(overlap_tokens)}）。'
                    ),
                })
                continue

            # Overlapping conditions / contradictory severity
            eval_a = _normalize_pattern_tokens(
                _as_list(ta.get('any_patterns')) + _as_list(la.get('satisfy_patterns')) + _as_list(la.get('violation_patterns'))
            )
            eval_b = _normalize_pattern_tokens(
                _as_list(tb.get('any_patterns')) + _as_list(lb.get('satisfy_patterns')) + _as_list(lb.get('violation_patterns'))
            )
            if eval_a and eval_b:
                inter = eval_a & eval_b
                union = eval_a | eval_b
                jaccard = len(inter) / len(union)
                if len(inter) >= 3 and jaccard >= 0.60:
                    sev_conflict = a.get('risk_level') != b.get('risk_level')
                    conflicts.append({
                        'conflict_type': 'contradictory_severity' if sev_conflict else 'overlapping_conditions',
                        'severity': 'blocking' if sev_conflict else 'warning',
                        'rule_ids': [a['rule_id'], b['rule_id']],
                        'discipline': a['discipline'],
                        'shared_study_types': shared_st,
                        'jaccard_overlap': round(jaccard, 4),
                        'risk_levels': [a.get('risk_level'), b.get('risk_level')],
                        'detail': (
                            f'规则 {a["rule_id"]} ({a.get("risk_level")}) 与 {b["rule_id"]} ({b.get("risk_level")}) '
                            f'在 {shared_st} 下条件重合度达 {jaccard:.2f}'
                            + (' 且风险等级矛盾。' if sev_conflict else '，存在规则重叠。')
                        ),
                    })

    return conflicts


# ===========================================================================
# SQLite WAL Quality Rule Store & Candidate Governance
# ===========================================================================

_STORE_INSTANCES: dict[tuple[str, str, bool], Any] = {}
_STORE_INSTANCES_LOCK = threading.Lock()


class QualityRuleStore:
    """Persistent SQLite WAL store for extensible 5-discipline scientific quality rules."""

    def __new__(cls, db_path: Path | str | None = None, *, seed_builtin: bool = True):
        path_key = str(Path(db_path or DEFAULT_RULES_DB_PATH).resolve())
        key = (cls.__name__, path_key, bool(seed_builtin))
        with _STORE_INSTANCES_LOCK:
            inst = _STORE_INSTANCES.get(key)
            if inst is None:
                inst = super().__new__(cls)
                inst._init_lock = threading.RLock()
                _STORE_INSTANCES[key] = inst
            return inst

    def __init__(self, db_path: Path | str | None = None, *, seed_builtin: bool = True):
        path = Path(db_path or DEFAULT_RULES_DB_PATH).resolve()
        sig = (str(path), bool(seed_builtin))
        with self._init_lock:
            if getattr(self, '_init_signature', None) == sig and path.is_file():
                return
            self.path = path
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._init_schema()
            if seed_builtin:
                self._seed_builtin_packs()
            self._init_signature = sig

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(self.path, timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute('PRAGMA busy_timeout=30000')
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            try:
                conn.execute('PRAGMA journal_mode=WAL')
            except sqlite3.OperationalError:
                pass
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS quality_disciplines (
                    discipline_id TEXT PRIMARY KEY,
                    label_zh TEXT NOT NULL,
                    label_en TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    is_builtin INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS quality_rules (
                    rule_id TEXT PRIMARY KEY,
                    discipline TEXT NOT NULL,
                    version TEXT NOT NULL,
                    status TEXT NOT NULL,
                    enabled INTEGER NOT NULL,
                    origin TEXT NOT NULL DEFAULT 'builtin',
                    approved_by TEXT NOT NULL DEFAULT 'system_builtin',
                    approved_at TEXT NOT NULL,
                    rule_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS quality_rule_versions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    rule_id TEXT NOT NULL,
                    version TEXT NOT NULL,
                    status TEXT NOT NULL,
                    enabled INTEGER NOT NULL,
                    change_actor TEXT NOT NULL,
                    change_reason TEXT NOT NULL DEFAULT '',
                    rule_json TEXT NOT NULL,
                    recorded_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS quality_rule_candidates (
                    candidate_id TEXT PRIMARY KEY,
                    rule_id TEXT NOT NULL,
                    discipline TEXT NOT NULL,
                    version TEXT NOT NULL,
                    origin TEXT NOT NULL,
                    proposer TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'candidate',
                    regression_passed INTEGER NOT NULL DEFAULT 0,
                    regression_report_json TEXT NOT NULL DEFAULT '{}',
                    reviewed_by TEXT NOT NULL DEFAULT '',
                    review_note TEXT NOT NULL DEFAULT '',
                    notes TEXT NOT NULL DEFAULT '',
                    rule_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS quality_rule_executions (
                    execution_id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL DEFAULT '',
                    document_hash TEXT NOT NULL DEFAULT '',
                    rule_id TEXT NOT NULL,
                    rule_version TEXT NOT NULL,
                    discipline TEXT NOT NULL,
                    study_type TEXT NOT NULL,
                    outcome_status TEXT NOT NULL,
                    risk_level TEXT NOT NULL,
                    evidence_count INTEGER NOT NULL DEFAULT 0,
                    requires_human_confirmation INTEGER NOT NULL DEFAULT 1,
                    details_json TEXT NOT NULL DEFAULT '{}',
                    executed_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_qr_discipline_status
                    ON quality_rules (discipline, status, enabled);
                CREATE INDEX IF NOT EXISTS idx_qrv_rule_id
                    ON quality_rule_versions (rule_id, id);
                CREATE INDEX IF NOT EXISTS idx_qrc_status_rule
                    ON quality_rule_candidates (status, rule_id);
                CREATE INDEX IF NOT EXISTS idx_qre_rule_project
                    ON quality_rule_executions (rule_id, project_id, executed_at);
                """
            )

    def _seed_builtin_packs(self) -> None:
        disciplines, rules = load_builtin_discipline_packs()
        now = _utc_now()
        with self._connect() as conn:
            for disc_id, meta in disciplines.items():
                conn.execute(
                    """
                    INSERT OR IGNORE INTO quality_disciplines
                        (discipline_id, label_zh, label_en, description, is_builtin, created_at, updated_at)
                    VALUES (?, ?, ?, ?, 1, ?, ?)
                    """,
                    (
                        disc_id,
                        meta['label_zh'],
                        meta.get('label_en', disc_id),
                        meta.get('description', ''),
                        now,
                        now,
                    ),
                )
            for rule in rules:
                row = conn.execute('SELECT rule_id FROM quality_rules WHERE rule_id = ?', (rule['rule_id'],)).fetchone()
                if row is not None:
                    continue
                payload = json.dumps(rule, ensure_ascii=False)
                conn.execute(
                    """
                    INSERT INTO quality_rules
                        (rule_id, discipline, version, status, enabled, origin, approved_by, approved_at, rule_json, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, 'builtin', 'builtin_pack', ?, ?, ?, ?)
                    """,
                    (
                        rule['rule_id'],
                        rule['discipline'],
                        rule['version'],
                        rule['status'],
                        1 if rule['enabled'] else 0,
                        now,
                        payload,
                        now,
                        rule['updated_at'],
                    ),
                )
                conn.execute(
                    """
                    INSERT INTO quality_rule_versions
                        (rule_id, version, status, enabled, change_actor, change_reason, rule_json, recorded_at)
                    VALUES (?, ?, ?, ?, 'builtin_pack', 'Initial built-in discipline rule seed', ?, ?)
                    """,
                    (
                        rule['rule_id'],
                        rule['version'],
                        rule['status'],
                        1 if rule['enabled'] else 0,
                        payload,
                        now,
                    ),
                )

    # ------------------------------------------------------------------
    # Discipline Registry (Built-in + Extensible Custom Disciplines)
    # ------------------------------------------------------------------

    def register_discipline(
        self,
        discipline_id: str,
        label_zh: str,
        *,
        label_en: str = '',
        description: str = '',
    ) -> dict[str, Any]:
        did = str(discipline_id or '').strip().lower()
        if not did or not re.match(r'^[a-z][a-z0-9_]{1,48}$', did):
            raise ValueError(f'Invalid discipline_id: {discipline_id!r}')
        lzh = str(label_zh or '').strip()
        if not lzh:
            raise ValueError('label_zh cannot be empty.')
        len_ = str(label_en or did).strip()
        desc = str(description or '').strip()
        now = _utc_now()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO quality_disciplines
                    (discipline_id, label_zh, label_en, description, is_builtin, created_at, updated_at)
                VALUES (?, ?, ?, ?, 0, ?, ?)
                ON CONFLICT(discipline_id) DO UPDATE SET
                    label_zh=excluded.label_zh,
                    label_en=excluded.label_en,
                    description=excluded.description,
                    updated_at=excluded.updated_at
                """,
                (did, lzh, len_, desc, now, now),
            )
            row = conn.execute('SELECT * FROM quality_disciplines WHERE discipline_id = ?', (did,)).fetchone()
        return self._row_to_discipline(row)

    def list_disciplines(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                'SELECT * FROM quality_disciplines ORDER BY is_builtin DESC, discipline_id ASC'
            ).fetchall()
        return [self._row_to_discipline(r) for r in rows]

    @staticmethod
    def _row_to_discipline(row: sqlite3.Row) -> dict[str, Any]:
        return {
            'discipline_id': row['discipline_id'],
            'label_zh': row['label_zh'],
            'label_en': row['label_en'],
            'description': row['description'],
            'is_builtin': bool(row['is_builtin']),
            'created_at': row['created_at'],
            'updated_at': row['updated_at'],
        }

    # ------------------------------------------------------------------
    # Production Rule Read / Enable / Disable / Version History
    # ------------------------------------------------------------------

    @staticmethod
    def _row_to_rule(row: sqlite3.Row) -> dict[str, Any]:
        data = json.loads(row['rule_json'])
        data['status'] = row['status']
        data['enabled'] = bool(row['enabled'])
        data['version'] = row['version']
        data['origin'] = row['origin']
        data['approved_by'] = row['approved_by']
        data['approved_at'] = row['approved_at']
        return data

    def get_rule(self, rule_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute('SELECT * FROM quality_rules WHERE rule_id = ?', (str(rule_id),)).fetchone()
        return self._row_to_rule(row) if row is not None else None

    def list_rules(
        self,
        *,
        discipline: str | None = None,
        study_type: str | None = None,
        status: str | None = None,
        enabled_only: bool = False,
        version_filter: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if discipline:
            clauses.append('discipline = ?')
            params.append(discipline)
        if status:
            clauses.append('status = ?')
            params.append(status)
        if enabled_only:
            clauses.append('enabled = 1 AND status = "active"')
        if version_filter:
            clauses.append('version = ?')
            params.append(version_filter)
        where = f'WHERE {" AND ".join(clauses)}' if clauses else ''
        with self._connect() as conn:
            rows = conn.execute(
                f'SELECT * FROM quality_rules {where} ORDER BY discipline ASC, rule_id ASC',
                params,
            ).fetchall()
        rules = [self._row_to_rule(r) for r in rows]
        if study_type:
            rules = [
                r for r in rules
                if '*' in _as_list(r.get('applicable_study_types')) or study_type in _as_list(r.get('applicable_study_types'))
            ]
        return rules

    def set_rule_enabled(
        self,
        rule_id: str,
        enabled: bool,
        *,
        actor: str = 'author',
        reason: str = '',
    ) -> dict[str, Any]:
        """Enable or disable an existing production rule and log version history."""
        now = _utc_now()
        with self._connect() as conn:
            row = conn.execute('SELECT * FROM quality_rules WHERE rule_id = ?', (str(rule_id),)).fetchone()
            if row is None:
                raise KeyError(f'Rule not found in production registry: {rule_id}')
            if row['status'] in ('candidate', 'rejected'):
                raise PermissionError(
                    f'Cannot directly enable/disable rule {rule_id} in status={row["status"]}; '
                    'use candidate regression & author approval workflow.'
                )
            new_status = 'active' if enabled else 'disabled'
            rule_obj = json.loads(row['rule_json'])
            rule_obj['enabled'] = bool(enabled)
            rule_obj['status'] = new_status
            rule_obj['updated_at'] = now
            payload = json.dumps(rule_obj, ensure_ascii=False)
            conn.execute(
                'UPDATE quality_rules SET status = ?, enabled = ?, rule_json = ?, updated_at = ? WHERE rule_id = ?',
                (new_status, 1 if enabled else 0, payload, now, str(rule_id)),
            )
            conn.execute(
                """
                INSERT INTO quality_rule_versions
                    (rule_id, version, status, enabled, change_actor, change_reason, rule_json, recorded_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(rule_id),
                    row['version'],
                    new_status,
                    1 if enabled else 0,
                    str(actor or 'author'),
                    str(reason or ('Enabled rule' if enabled else 'Disabled rule')),
                    payload,
                    now,
                ),
            )
            updated = conn.execute('SELECT * FROM quality_rules WHERE rule_id = ?', (str(rule_id),)).fetchone()
        return self._row_to_rule(updated)

    def list_rule_versions(self, rule_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                'SELECT * FROM quality_rule_versions WHERE rule_id = ? ORDER BY id ASC',
                (str(rule_id),),
            ).fetchall()
        return [
            {
                'history_id': r['id'],
                'rule_id': r['rule_id'],
                'version': r['version'],
                'status': r['status'],
                'enabled': bool(r['enabled']),
                'change_actor': r['change_actor'],
                'change_reason': r['change_reason'],
                'recorded_at': r['recorded_at'],
                'rule': json.loads(r['rule_json']),
            }
            for r in rows
        ]

    def detect_rule_conflicts(
        self,
        rules: list[dict[str, Any]] | None = None,
        *,
        discipline: str | None = None,
        include_candidates: bool = False,
    ) -> list[dict[str, Any]]:
        if rules is not None:
            return detect_rule_conflicts(rules, discipline=discipline)
        target_rules = self.list_rules(discipline=discipline)
        if include_candidates:
            for cand in self.list_candidates(status='candidate', discipline=discipline):
                target_rules.append(cand['rule'])
        return detect_rule_conflicts(target_rules, discipline=discipline)

    # ------------------------------------------------------------------
    # Candidate Rule Staging & Governance (NEVER Auto-Active!)
    # ------------------------------------------------------------------

    @staticmethod
    def _row_to_candidate(row: sqlite3.Row) -> dict[str, Any]:
        return {
            'candidate_id': row['candidate_id'],
            'rule_id': row['rule_id'],
            'discipline': row['discipline'],
            'version': row['version'],
            'origin': row['origin'],
            'proposer': row['proposer'],
            'status': row['status'],
            'enabled': False,
            'regression_passed': bool(row['regression_passed']),
            'regression_report': json.loads(row['regression_report_json'] or '{}'),
            'reviewed_by': row['reviewed_by'],
            'review_note': row['review_note'],
            'notes': row['notes'],
            'rule': json.loads(row['rule_json']),
            'created_at': row['created_at'],
            'updated_at': row['updated_at'],
        }

    def submit_candidate_rule(
        self,
        rule: dict[str, Any],
        *,
        origin: str = 'model_proposed',
        proposer: str = 'model',
        notes: str = '',
    ) -> dict[str, Any]:
        """Stage a new or updated rule strictly into `candidate` status (NEVER auto-active).

        Even if `rule` specifies `status='active'` or `enabled=True`, this gate forcibly
        overrides both to `status='candidate'` and `enabled=False`.
        """
        if origin not in VALID_CANDIDATE_ORIGINS:
            raise ValueError(f'origin must be in {VALID_CANDIDATE_ORIGINS}, got {origin!r}')

        validated = validate_rule_schema(rule)
        # HARD GOVERNANCE GATE: candidate rules are NEVER active or enabled on submission
        validated['status'] = 'candidate'
        validated['enabled'] = False
        now = _utc_now()
        validated['updated_at'] = validated.get('updated_at') or now

        # Auto-ensure discipline exists or allow custom discipline if already registered
        with self._connect() as conn:
            disc_row = conn.execute(
                'SELECT discipline_id FROM quality_disciplines WHERE discipline_id = ?',
                (validated['discipline'],),
            ).fetchone()
            if disc_row is None:
                raise ValueError(
                    f'Discipline {validated["discipline"]!r} is not registered; '
                    'call register_discipline() first.'
                )

            candidate_id = f'cand_{uuid4().hex[:12]}'
            payload = json.dumps(validated, ensure_ascii=False)
            conn.execute(
                """
                INSERT INTO quality_rule_candidates
                    (candidate_id, rule_id, discipline, version, origin, proposer, status,
                     regression_passed, regression_report_json, notes, rule_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, 'candidate', 0, '{}', ?, ?, ?, ?)
                """,
                (
                    candidate_id,
                    validated['rule_id'],
                    validated['discipline'],
                    validated['version'],
                    origin,
                    str(proposer or origin),
                    str(notes or ''),
                    payload,
                    now,
                    now,
                ),
            )
            conn.execute(
                """
                INSERT INTO quality_rule_versions
                    (rule_id, version, status, enabled, change_actor, change_reason, rule_json, recorded_at)
                VALUES (?, ?, 'candidate', 0, ?, ?, ?, ?)
                """,
                (
                    validated['rule_id'],
                    validated['version'],
                    f'{origin}:{proposer}',
                    f'Submitted candidate {candidate_id} (staged, inactive)',
                    payload,
                    now,
                ),
            )
            row = conn.execute(
                'SELECT * FROM quality_rule_candidates WHERE candidate_id = ?',
                (candidate_id,),
            ).fetchone()
        return self._row_to_candidate(row)

    def _resolve_candidate_row(self, conn: sqlite3.Connection, candidate_id: str) -> sqlite3.Row:
        row = conn.execute(
            'SELECT * FROM quality_rule_candidates WHERE candidate_id = ?',
            (str(candidate_id),),
        ).fetchone()
        if row is None:
            # Allow lookup by rule_id if a unique candidate exists
            matches = conn.execute(
                'SELECT * FROM quality_rule_candidates WHERE rule_id = ? ORDER BY created_at DESC',
                (str(candidate_id),),
            ).fetchall()
            if len(matches) == 1:
                row = matches[0]
        if row is None:
            raise KeyError(f'Candidate rule not found: {candidate_id}')
        return row

    def get_candidate(self, candidate_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            try:
                row = self._resolve_candidate_row(conn, candidate_id)
            except KeyError:
                return None
        return self._row_to_candidate(row)

    def list_candidates(
        self,
        *,
        status: str | None = None,
        discipline: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if status:
            clauses.append('status = ?')
            params.append(status)
        if discipline:
            clauses.append('discipline = ?')
            params.append(discipline)
        where = f'WHERE {" AND ".join(clauses)}' if clauses else ''
        with self._connect() as conn:
            rows = conn.execute(
                f'SELECT * FROM quality_rule_candidates {where} ORDER BY created_at DESC',
                params,
            ).fetchall()
        return [self._row_to_candidate(r) for r in rows]

    def run_candidate_regression_tests(self, candidate_id: str) -> dict[str, Any]:
        """Run all rule test_cases + conflict & discipline regression checks for a candidate rule."""
        with self._connect() as conn:
            row = self._resolve_candidate_row(conn, candidate_id)
            cand = self._row_to_candidate(row)

        rule = cand['rule']
        test_cases = _as_list(rule.get('test_cases'))
        case_results: list[dict[str, Any]] = []
        all_cases_passed = len(test_cases) >= 1

        for idx, tc in enumerate(test_cases, start=1):
            if not isinstance(tc, dict):
                all_cases_passed = False
                case_results.append({'index': idx, 'passed': False, 'error': 'Test case must be a dict.'})
                continue
            doc = tc.get('document')
            if not isinstance(doc, dict):
                doc = {
                    'manuscript': {
                        'title': str(tc.get('title') or tc.get('name') or f'Test {idx}'),
                        'paragraphs': [{'id': 'p1', 'kind': 'paragraph', 'text': str(tc.get('text') or '')}],
                    },
                    'experiment': _as_dict(tc.get('experiment')),
                    'references': [],
                }
            st = str(tc.get('study_type') or 'unknown')
            expected_status = str(tc.get('expected_status') or '')
            ev = evaluate_rule_on_document(rule, doc, study_type=st)
            actual_status = ev['status']
            passed = actual_status == expected_status
            if not passed:
                all_cases_passed = False
            case_results.append({
                'index': idx,
                'name': str(tc.get('name') or f'case_{idx}'),
                'study_type': st,
                'expected_status': expected_status,
                'actual_status': actual_status,
                'passed': passed,
            })

        # Conflict check against active rules in the same discipline
        active_rules = self.list_rules(discipline=rule['discipline'], enabled_only=True)
        existing_same_id = next((r for r in active_rules if r['rule_id'] == rule['rule_id']), None)
        comparison_pool = [r for r in active_rules if r['rule_id'] != rule['rule_id']] + [rule]
        conflicts = detect_rule_conflicts(comparison_pool, discipline=rule['discipline'])
        blocking_conflicts = [c for c in conflicts if c.get('severity') == 'blocking']

        version_upgrade_valid = True
        version_note = ''
        if existing_same_id is not None:
            if _parse_version_tuple(rule['version']) <= _parse_version_tuple(existing_same_id['version']):
                version_upgrade_valid = False
                version_note = (
                    f'Candidate updates existing rule {rule["rule_id"]} but version {rule["version"]} '
                    f'is not strictly greater than active version {existing_same_id["version"]}.'
                )

        # Also verify existing active rules in the discipline still pass their own test cases
        existing_regression_failures: list[dict[str, Any]] = []
        for ex_rule in active_rules:
            if ex_rule['rule_id'] == rule['rule_id']:
                continue
            for tc in _as_list(ex_rule.get('test_cases')):
                if not isinstance(tc, dict):
                    continue
                doc = {
                    'manuscript': {
                        'title': str(tc.get('name') or ex_rule['rule_id']),
                        'paragraphs': [{'id': 'p1', 'kind': 'paragraph', 'text': str(tc.get('text') or '')}],
                    },
                    'experiment': _as_dict(tc.get('experiment')),
                    'references': [],
                }
                ev = evaluate_rule_on_document(ex_rule, doc, study_type=str(tc.get('study_type') or 'unknown'))
                if ev['status'] != str(tc.get('expected_status') or ''):
                    existing_regression_failures.append({
                        'rule_id': ex_rule['rule_id'],
                        'case': tc.get('name'),
                        'expected': tc.get('expected_status'),
                        'actual': ev['status'],
                    })

        overall_passed = (
            len(test_cases) >= 1
            and all_cases_passed
            and len(blocking_conflicts) == 0
            and version_upgrade_valid
            and len(existing_regression_failures) == 0
        )

        report = {
            'candidate_id': cand['candidate_id'],
            'rule_id': rule['rule_id'],
            'version': rule['version'],
            'passed': overall_passed,
            'executed_at': _utc_now(),
            'total_test_cases': len(test_cases),
            'passed_test_cases': sum(1 for c in case_results if c.get('passed')),
            'case_results': case_results,
            'conflicts': conflicts,
            'blocking_conflict_count': len(blocking_conflicts),
            'version_upgrade_valid': version_upgrade_valid,
            'version_note': version_note,
            'existing_discipline_regression_failures': existing_regression_failures,
            'auto_activated': False,
        }

        now = _utc_now()
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE quality_rule_candidates
                SET regression_passed = ?, regression_report_json = ?, updated_at = ?
                WHERE candidate_id = ?
                """,
                (1 if overall_passed else 0, json.dumps(report, ensure_ascii=False), now, cand['candidate_id']),
            )
        return report

    def approve_candidate_rule(
        self,
        candidate_id: str,
        *,
        reviewer: str = 'author',
        note: str = '',
    ) -> dict[str, Any]:
        """Promote a candidate rule to active production status.

        HARD GOVERNANCE GATES:
          1. `reviewer` MUST be `'author'` (raises `PermissionError` otherwise).
          2. Candidate MUST have `regression_passed == True` (raises `ValueError` otherwise).
        """
        if str(reviewer or '').strip().lower() != 'author':
            raise PermissionError(
                f'Governance gate blocked approval by reviewer={reviewer!r}: '
                'only explicit human author approval (reviewer="author") may activate candidate rules.'
            )

        now = _utc_now()
        with self._connect() as conn:
            row = self._resolve_candidate_row(conn, candidate_id)
            cand = self._row_to_candidate(row)
            if cand['status'] == 'rejected':
                raise ValueError(f'Candidate {cand["candidate_id"]} has already been rejected.')
            if not cand['regression_passed']:
                raise ValueError(
                    f'Governance gate blocked activation of candidate {cand["candidate_id"]}: '
                    'run_candidate_regression_tests() must pass before author approval.'
                )

            rule_obj = copy.deepcopy(cand['rule'])
            rule_obj['status'] = 'active'
            rule_obj['enabled'] = True
            rule_obj['updated_at'] = now
            payload = json.dumps(rule_obj, ensure_ascii=False)

            conn.execute(
                """
                INSERT INTO quality_rules
                    (rule_id, discipline, version, status, enabled, origin, approved_by, approved_at, rule_json, created_at, updated_at)
                VALUES (?, ?, ?, 'active', 1, ?, 'author', ?, ?, ?, ?)
                ON CONFLICT(rule_id) DO UPDATE SET
                    discipline=excluded.discipline,
                    version=excluded.version,
                    status='active',
                    enabled=1,
                    origin=excluded.origin,
                    approved_by='author',
                    approved_at=excluded.approved_at,
                    rule_json=excluded.rule_json,
                    updated_at=excluded.updated_at
                """,
                (
                    rule_obj['rule_id'],
                    rule_obj['discipline'],
                    rule_obj['version'],
                    cand['origin'],
                    now,
                    payload,
                    now,
                    now,
                ),
            )
            conn.execute(
                """
                INSERT INTO quality_rule_versions
                    (rule_id, version, status, enabled, change_actor, change_reason, rule_json, recorded_at)
                VALUES (?, ?, 'active', 1, 'author', ?, ?, ?)
                """,
                (
                    rule_obj['rule_id'],
                    rule_obj['version'],
                    str(note or f'Approved candidate {cand["candidate_id"]} after passing regression tests'),
                    payload,
                    now,
                ),
            )
            conn.execute(
                """
                UPDATE quality_rule_candidates
                SET status = 'approved', reviewed_by = 'author', review_note = ?, updated_at = ?
                WHERE candidate_id = ?
                """,
                (str(note or 'Approved by author'), now, cand['candidate_id']),
            )
            active_row = conn.execute(
                'SELECT * FROM quality_rules WHERE rule_id = ?',
                (rule_obj['rule_id'],),
            ).fetchone()
        return self._row_to_rule(active_row)

    def reject_candidate_rule(
        self,
        candidate_id: str,
        *,
        reviewer: str = 'author',
        reason: str = '',
    ) -> dict[str, Any]:
        if str(reviewer or '').strip().lower() != 'author':
            raise PermissionError('Only reviewer="author" may formally reject candidate rules.')
        now = _utc_now()
        with self._connect() as conn:
            row = self._resolve_candidate_row(conn, candidate_id)
            cand = self._row_to_candidate(row)
            conn.execute(
                """
                UPDATE quality_rule_candidates
                SET status = 'rejected', reviewed_by = 'author', review_note = ?, updated_at = ?
                WHERE candidate_id = ?
                """,
                (str(reason or 'Rejected by author'), now, cand['candidate_id']),
            )
            conn.execute(
                """
                INSERT INTO quality_rule_versions
                    (rule_id, version, status, enabled, change_actor, change_reason, rule_json, recorded_at)
                VALUES (?, ?, 'rejected', 0, 'author', ?, ?, ?)
                """,
                (
                    cand['rule_id'],
                    cand['version'],
                    str(reason or f'Rejected candidate {cand["candidate_id"]}'),
                    json.dumps(cand['rule'], ensure_ascii=False),
                    now,
                ),
            )
            updated = conn.execute(
                'SELECT * FROM quality_rule_candidates WHERE candidate_id = ?',
                (cand['candidate_id'],),
            ).fetchone()
        return self._row_to_candidate(updated)

    # ------------------------------------------------------------------
    # Rule Execution Audit Log
    # ------------------------------------------------------------------

    def record_rule_execution(
        self,
        rule_id: str,
        *,
        rule_version: str,
        discipline: str,
        study_type: str,
        outcome_status: str,
        risk_level: str,
        evidence_count: int = 0,
        requires_human_confirmation: bool = True,
        document_hash: str = '',
        project_id: str = '',
        details: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        exec_id = f'qrex_{uuid4().hex[:14]}'
        now = _utc_now()
        det_json = json.dumps(details or {}, ensure_ascii=False)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO quality_rule_executions
                    (execution_id, project_id, document_hash, rule_id, rule_version, discipline,
                     study_type, outcome_status, risk_level, evidence_count,
                     requires_human_confirmation, details_json, executed_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    exec_id,
                    str(project_id or ''),
                    str(document_hash or ''),
                    str(rule_id),
                    str(rule_version),
                    str(discipline),
                    str(study_type),
                    str(outcome_status),
                    str(risk_level),
                    int(evidence_count),
                    1 if requires_human_confirmation else 0,
                    det_json,
                    now,
                ),
            )
        return {
            'execution_id': exec_id,
            'project_id': str(project_id or ''),
            'document_hash': str(document_hash or ''),
            'rule_id': str(rule_id),
            'rule_version': str(rule_version),
            'discipline': str(discipline),
            'study_type': str(study_type),
            'outcome_status': str(outcome_status),
            'risk_level': str(risk_level),
            'evidence_count': int(evidence_count),
            'requires_human_confirmation': bool(requires_human_confirmation),
            'executed_at': now,
        }

    def list_rule_executions(
        self,
        *,
        rule_id: str | None = None,
        project_id: str | None = None,
        discipline: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if rule_id:
            clauses.append('rule_id = ?')
            params.append(rule_id)
        if project_id:
            clauses.append('project_id = ?')
            params.append(project_id)
        if discipline:
            clauses.append('discipline = ?')
            params.append(discipline)
        where = f'WHERE {" AND ".join(clauses)}' if clauses else ''
        params.append(max(1, min(1000, int(limit))))
        with self._connect() as conn:
            rows = conn.execute(
                f'SELECT * FROM quality_rule_executions {where} ORDER BY executed_at DESC LIMIT ?',
                params,
            ).fetchall()
        return [
            {
                'execution_id': r['execution_id'],
                'project_id': r['project_id'],
                'document_hash': r['document_hash'],
                'rule_id': r['rule_id'],
                'rule_version': r['rule_version'],
                'discipline': r['discipline'],
                'study_type': r['study_type'],
                'outcome_status': r['outcome_status'],
                'risk_level': r['risk_level'],
                'evidence_count': r['evidence_count'],
                'requires_human_confirmation': bool(r['requires_human_confirmation']),
                'details': json.loads(r['details_json'] or '{}'),
                'executed_at': r['executed_at'],
            }
            for r in rows
        ]


__all__ = [
    'BUILTIN_DISCIPLINE_MODULES',
    'DEFAULT_RULES_DB_PATH',
    'REQUIRED_RULE_FIELDS',
    'SCHEMA_QUALITY_RULES',
    'VALID_CANDIDATE_ORIGINS',
    'VALID_EVALUATION_MODES',
    'VALID_RISK_LEVELS',
    'VALID_RULE_STATUSES',
    'VALID_STUDY_TYPES',
    'QualityRuleStore',
    'detect_rule_conflicts',
    'evaluate_rule_on_document',
    'load_builtin_discipline_packs',
    'validate_rule_schema',
]
