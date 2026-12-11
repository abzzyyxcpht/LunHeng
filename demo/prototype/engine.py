"""Deterministic checks over submitted evidence; no simulated LLM responses.

Hashes establish internal consistency only, not independent notarization.
All data in the bundled example are synthetic; no real model was trained.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
from fractions import Fraction
from pathlib import Path
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parent
ROLE_NAMES = {'data': '数据完整性审查员', 'statistics': '统计复核员',
              'scope': '主张边界审查员', 'references': '引文证据审查员', 'ledger': '数值一致性审查员'}
SCHEMA_VERSION = '1.1'
# A review sealed before the ledger role existed keeps its own role set when verified.
SCHEMA_ROLES = {'1.0': frozenset(('data', 'statistics', 'scope', 'references')),
                SCHEMA_VERSION: frozenset(ROLE_NAMES)}


def digest(value):
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)
    return hashlib.sha256(encoded.encode('utf-8')).hexdigest()


def sample_input():
    return json.loads((ROOT / 'data/sample.json').read_text(encoding='utf-8'))


def sample_revision():
    return json.loads((ROOT / 'data/sample_revision.json').read_text(encoding='utf-8'))


def validate_input(doc):
    validated_input_hash(doc)
    return doc


def validated_input_hash(doc):
    """Validate an input and return the canonical digest computed by the validation."""
    if not isinstance(doc, dict):
        raise ValueError('输入必须为 JSON 对象')
    manuscript = doc.get('manuscript')
    experiment = doc.get('experiment')
    if not isinstance(manuscript, dict) or not isinstance(experiment, dict):
        raise ValueError('必须提供 manuscript 与 experiment 对象')
    collections = [('paragraphs', manuscript.get('paragraphs', [])),
                   ('test_rows', experiment.get('test_rows', [])), ('references', doc.get('references', []))]
    for name, rows in collections:
        if not isinstance(rows, list) or len(rows) > 10000:
            raise ValueError(f'{name} 必须为数组，且不能超过 10000 条')
        ids = []
        for row in rows:
            if not isinstance(row, dict) or not isinstance(row.get('id'), str) or not row['id'].strip():
                raise ValueError(f'{name} 每条记录必须有非空字符串 id')
            ids.append(row['id'])
        if len(ids) != len(set(ids)):
            raise ValueError(f'{name} 有重复 id，拒绝计算以免样本重复计数')
    for row in experiment.get('test_rows', []):
        if any(type(row.get(k)) is not int or row[k] not in (0, 1) for k in ('y_true', 'y_pred')):
            raise ValueError('此原型的二分类标签 y_true/y_pred 必须为整数 0 或 1')
    train = experiment.get('train_ids', [])
    if not isinstance(train, list) or any(not isinstance(x, str) or not x.strip() for x in train):
        raise ValueError('train_ids 必须为非空字符串数组')
    if len(train) != len(set(train)):
        raise ValueError('train_ids 有重复 id')
    reported = experiment.get('reported_accuracy')
    if reported is not None and (type(reported) not in (int, float) or not 0 <= reported <= 1 or not math.isfinite(reported)):
        raise ValueError('reported_accuracy 必须为 0 到 1 的有限数值')
    if 'reported_accuracy_decimals' in experiment:
        decimals = experiment['reported_accuracy_decimals']
        if type(decimals) is not int or not 0 <= decimals <= 12 or reported is None:
            raise ValueError('reported_accuracy_decimals 必须为0到12的整数，且须同时提供 reported_accuracy')
    sites = experiment.get('sites', [])
    if not isinstance(sites, list) or any(not isinstance(x, str) or not x.strip() for x in sites):
        raise ValueError('sites 必须为字符串数组')
    scope = manuscript.get('claim_scope', 'unspecified')
    if scope not in ('local', 'global', 'unspecified'):
        raise ValueError('claim_scope 必须为 local/global/unspecified')
    if any(not isinstance(p.get('text'), str) for p in manuscript.get('paragraphs', [])):
        raise ValueError('每个段落必须有 text 字符串')
    for reference in doc.get('references', []):
        for field in ('paragraph_id', 'title', 'doi', 'excerpt'):
            if field in reference and not isinstance(reference[field], str):
                raise ValueError(f'references.{field} 必须为字符串')
        if 'paragraph_id' in reference and not reference['paragraph_id'].strip():
            raise ValueError('references.paragraph_id 必须为非空字符串')
    return digest(doc)


def compare_reported_accuracy(correct_count, total_count, reported, decimals=None):
    """Compare a count-derived ratio with an author's reported percentage.

    Declared precision uses an inclusive half-last-unit interval in percentage
    units. Decimal input and integer counts are compared as exact rationals;
    the missing-precision branch intentionally retains the old float 1e-8 rule.
    Compatibility says nothing about the authenticity of the submitted records.
    """
    if (type(correct_count) is not int or type(total_count) is not int
            or not 0 <= correct_count <= total_count):
        raise ValueError('准确率比较需要有效的正确数和总数')
    if reported is not None and (type(reported) not in (int, float)
                                or not math.isfinite(reported) or not 0 <= reported <= 1):
        raise ValueError('reported_accuracy 必须为0到1的有限数值')
    if decimals is not None and (type(decimals) is not int or not 0 <= decimals <= 12 or reported is None):
        raise ValueError('百分数声明精度须为0到12的整数，且须提供报告值')
    ratio = correct_count / total_count if total_count else None
    percent = 100 * correct_count / total_count if total_count else None
    compatible = None
    tolerance = .5 * 10 ** (-decimals) if decimals is not None else 1e-6
    if ratio is not None and reported is not None:
        compatible = (abs(Fraction(100 * correct_count, total_count) - Fraction(str(reported)) * 100)
                      <= Fraction(1, 2 * 10 ** decimals)) if decimals is not None else abs(ratio - reported) <= 1e-8
    return {'reported_ratio': reported, 'reported_percent': reported * 100 if reported is not None else None,
            'reported_accuracy_decimals': decimals, 'actual_ratio': ratio, 'actual_percent': percent,
            'mode': 'declared_rounding' if decimals is not None else 'legacy_exact',
            'tolerance_percent': tolerance, 'compatible': compatible,
            'status': 'unverified' if compatible is None else ('clear' if compatible else 'confirmed')}


def anchor(kind, ref, label):
    return {'kind': kind, 'ref': ref, 'label': label}


def issue(key, role, status, severity, title, detail, anchors, evidence, action):
    return dict(id=key, role=role, status=status, severity=severity, title=title,
                detail=detail, anchors=anchors, evidence=evidence, action=action)


def role_result(role, findings, checks):
    from prototype.json_values import transport_numbers
    return transport_numbers({'id': role, 'name': ROLE_NAMES[role], 'method': 'deterministic-evidence-check',
            'findings': findings, 'checks': checks})


def audit_role(role, doc):
    """Each role receives only input evidence, never another role's prose."""
    if role == 'ledger':
        from prototype.ledger_rules import audit_ledger
        return audit_ledger(doc)
    exp, manuscript = doc['experiment'], doc['manuscript']
    paragraphs = {p['id'] for p in manuscript.get('paragraphs', [])}

    def para(identifier):
        return anchor('paragraph', identifier, f'稿件 §{identifier}') if identifier in paragraphs else anchor('manuscript', 'manuscript', '稿件结构化声明')

    rows, train = exp.get('test_rows', []), exp.get('train_ids', [])
    if role == 'data':
        key = 'data.leakage'
        overlap = sorted(set(train) & {r['id'] for r in rows})
        status = 'unverified' if not train or not rows else ('confirmed' if overlap else 'clear')
        findings = [] if status == 'clear' else [issue(key, role, status, 'high',
            '训练集与测试集存在样本交集' if overlap else '拆分证据不足，尚不能验证独立性',
            f'按样本 id 求交集得到 {len(overlap)} 项。此检查不识别不同 id 下的近重复样本。',
            [para('P2'), anchor('data', 'experiment.train_ids', '训练集清单'), anchor('table', 'experiment.test_rows', '测试逐行记录')],
            [{'label': '重叠样本 id', 'value': overlap}, {'label': '训练条数', 'value': len(train)}, {'label': '测试条数', 'value': len(rows)}],
            '提供互斥的拆分清单及重新评估记录；真实研究需重新训练并复算。')]
        return role_result(role, findings, {key: status})
    if role == 'statistics':
        key = 'statistics.accuracy'
        correct_count = sum(r['y_true'] == r['y_pred'] for r in rows)
        reported = exp.get('reported_accuracy')
        comparison = compare_reported_accuracy(correct_count, len(rows), reported, exp.get('reported_accuracy_decimals'))
        accuracy, status = comparison['actual_ratio'], comparison['status']
        findings = [] if status == 'clear' else [issue(key, role, status, 'high',
            '报告准确率与逐行复算不一致' if status == 'confirmed' else '缺少逐行预测或报告值，无法复算',
            '准确率 = 预测正确条数 / 测试条数；仅对上传记录负责，不证明数据真实性或统计显著性。',
            [para('P3'), anchor('table', 'experiment.reported_accuracy', '表 1 报告准确率'), anchor('table', 'experiment.test_rows', '测试逐行记录')],
            [{'label': '报告准确率', 'value': reported}, {'label': '复算准确率', 'value': accuracy}, {'label': '测试样本量', 'value': len(rows)}],
            '纠正表格和正文数值，补充样本级预测、划分规则和不确定性说明。')]
        return role_result(role, findings, {key: status})
    if role == 'scope':
        key = 'scope.generalization'
        scope, sites = manuscript.get('claim_scope', 'unspecified'), exp.get('sites', [])
        # Global claims cannot be established from a finite list of sites alone.
        status = 'confirmed' if scope == 'global' and len(set(sites)) <= 1 and sites else ('clear' if scope == 'local' and sites and rows else 'unverified')
        findings = [] if status == 'clear' else [issue(key, role, status, 'medium',
            '普遍适用主张超出当前样本覆盖' if status == 'confirmed' else '外推边界需要人工与外部证据核验',
            '结构化主张声明与站点覆盖对照；未进行自然语言蕴含或自动领域判断。',
            [para('P4'), anchor('data', 'experiment.sites', '样本来源站点')],
            [{'label': '主张范围', 'value': scope}, {'label': '来源站点', 'value': sites}, {'label': '测试样本量', 'value': len(rows)}],
            '将结论限定于本次合成样本；真实外推需独立外部验证并由作者判断。')]
        return role_result(role, findings, {key: status})
    if role == 'references':
        findings, checks = [], {}
        for reference in doc.get('references', []):
            key = 'references.' + reference['id']
            # A user-provided verified flag or DOI is never treated as source verification.
            checks[key] = 'unverified'
            has_excerpt = bool(reference.get('excerpt'))
            findings.append(issue(key, role, 'unverified', 'medium',
                '引文支持关系尚待全文核验',
                '已提供作者摘录，但来源真实性及支持关系仍需人工核验。' if has_excerpt else '当前仅有引文元数据，未访问全文，不能判定其支持或反驳稿件主张。',
                [para(reference.get('paragraph_id', 'P4')), anchor('reference', reference['id'], reference['id'])],
                [{'label': '标题', 'value': reference.get('title', '')}, {'label': 'DOI（作者提供，未解析）', 'value': reference.get('doi', '')},
                 {'label': '证据层级', 'value': 'author-supplied-excerpt' if has_excerpt else 'metadata-only'},
                 {'label': '主张/摘录内容哈希', 'value': digest({'reference': reference, 'paragraphs': manuscript.get('paragraphs', [])})}],
                '提交可合法访问的原文、页码和对应主张；未命中不等于伪造，全文不可得不等于不支持。'))
        return role_result(role, findings, checks)
    raise ValueError('未知审查角色')


def metrics(doc):
    rows = doc['experiment'].get('test_rows', [])
    return {'computed_accuracy': sum(r['y_true'] == r['y_pred'] for r in rows) / len(rows) if rows else None,
            'reported_accuracy': doc['experiment'].get('reported_accuracy'), 'test_n': len(rows),
            'overlap_ids': sorted(set(doc['experiment'].get('train_ids', [])) & {r['id'] for r in rows})}


def summary(findings):
    result = {status: sum(f['status'] == status for f in findings) for status in ('confirmed', 'unverified', 'resolved')}
    result['decision'] = '需修订' if result['confirmed'] else ('待补证' if result['unverified'] else '当前规则未发现未闭合问题')
    return result


def _result_payload(result):
    return {k: v for k, v in result.items() if k not in ('events', 'integrity')}


def seal(result, previous_events=None, action='initial-review'):
    from prototype.json_values import transport_numbers
    result={key:(value if key=='input_snapshot' else transport_numbers(value)) for key,value in result.items()}
    events = copy.deepcopy(previous_events or [])
    result_hash = digest(_result_payload(result))
    event = {'sequence': len(events) + 1, 'action': action, 'version': result['version'], 'mode': result['mode'],
             'timestamp': datetime.now(timezone.utc).isoformat(), 'input_hash': result['input_hash'],
             'result_hash': result_hash, 'previous_hash': events[-1]['hash'] if events else '0' * 64}
    event['hash'] = digest(event)
    events.append(event)
    result['events'] = events
    result['integrity'] = {'algorithm': 'SHA-256', 'result_hash': result_hash, 'chain_head': event['hash'],
                           'scope': '仅证明当前包内部一致性；没有外部签名、可信时间戳或防篡改存证。'}
    return result


def verify_review(result):
    try:
        expected_roles = SCHEMA_ROLES.get(result['schema_version'])
        if (expected_roles is None or type(result['version']) is not int
                or result['version'] < 1 or result['mode'] not in ('offline-rules', 'openjiuwen-workflow')):
            return False
        validate_input(result['input_snapshot'])
        roles = result['roles']
        if (not isinstance(roles, list) or len(roles) != len(expected_roles)
                or {role['id'] for role in roles} != expected_roles):
            return False
        for role in roles:
            if (not isinstance(role['checks'], dict)
                    or any(not isinstance(k, str) or v not in ('clear', 'confirmed', 'unverified')
                           for k, v in role['checks'].items())):
                return False
        for findings in [result['findings'], *(role['findings'] for role in roles)]:
            if not isinstance(findings, list):
                return False
            for finding in findings:
                if (not isinstance(finding, dict) or not isinstance(finding['id'], str)
                        or not finding['id'] or finding['role'] not in ROLE_NAMES
                        or finding['status'] not in ('confirmed', 'unverified', 'resolved')
                        or not isinstance(finding['detail'], str)):
                    return False
        if digest(result['input_snapshot']) != result['input_hash']:
            return False
        previous = '0' * 64
        for index, event in enumerate(result['events'], 1):
            if event['sequence'] != index or event['previous_hash'] != previous:
                return False
            if digest({k: v for k, v in event.items() if k != 'hash'}) != event['hash']:
                return False
            previous = event['hash']
        expected = digest(_result_payload(result))
        last = result['events'][-1]
        return (result['integrity']['chain_head'] == previous and last['input_hash'] == result['input_hash']
                and last['version'] == result['version'] and last['result_hash'] == expected
                and result['integrity']['result_hash'] == expected)
    except (KeyError, TypeError, ValueError, IndexError):
        return False


def validate_rebuttal(previous, response):
    if not verify_review(previous):
        raise ValueError('历史审计包完整性或结构校验失败，请重新提交原始材料审查')
    if not isinstance(response, str) or len(response) > 20000:
        raise ValueError('response 必须为不超过 20000 字符的字符串')


def restore_review(stored, fresh):
    """The initial review a paused run continues with, checked against a recomputation.

    A stored review of the current schema must reproduce exactly. One sealed
    before the ledger role existed (schema 1.0) may continue when its material
    hash and every stored role output reproduce; the added role is computed by
    the targeted re-review.
    """
    if not verify_review(stored):
        raise ValueError('历史审计包完整性或结构校验失败，请重新提交原始材料审查')
    if stored['schema_version'] == SCHEMA_VERSION:
        if stored['integrity']['result_hash'] != fresh['integrity']['result_hash']:
            # Reviews issued before explicit Chinese split assignments used the
            # same envelope schema. Rebuild that exact initial result before resuming.
            from .ledger_rules import audit_ledger
            doc = fresh['input_snapshot']
            legacy_roles = [audit_ledger(doc, legacy_split_binding=True) if role['id'] == 'ledger' else role
                            for role in fresh['roles']]
            legacy = assemble_review(doc, legacy_roles, fresh['mode'])
            if stored['integrity']['result_hash'] != legacy['integrity']['result_hash']:
                raise ValueError('恢复运行时初始材料或规则结果不一致。')
    else:
        current = {role['id']: role for role in fresh['roles']}
        if stored['input_hash'] != fresh['input_hash'] or any(
                digest(current.get(role['id'])) != digest(role) for role in stored['roles']):
            raise ValueError('恢复运行时初始材料或规则结果不一致。')
    return copy.deepcopy(stored)


def assemble_review(doc, roles, mode='offline-rules'):
    """Chair merges structured outputs only; it has no inference authority."""
    findings = [copy.deepcopy(f) for role in roles for f in role['findings']]
    return seal({'schema_version': SCHEMA_VERSION, 'version': 1, 'input_hash': digest(doc), 'input_snapshot': copy.deepcopy(doc),
                 'mode': mode, 'roles': roles, 'findings': findings, 'summary': summary(findings), 'metrics': metrics(doc),
                 'limitations': ['规则仅覆盖显式结构化证据；不执行任意论文的语义审稿。',
                                 '数值一致性规则只比较能读出角色、指标与数据划分的数字；未发现不代表全文数值一致。',
                                 '未调用大模型，未验证模型审稿质量；不作录用、拒稿或科研诚信裁决。',
                                 '示例是合成记录，无真实模型训练；证据来源真实性须由人核验。']})


def review(doc):
    validate_input(doc)
    return assemble_review(doc, [audit_role(role, copy.deepcopy(doc)) for role in ROLE_NAMES])


def _role_input(role, doc):
    exp = doc['experiment']
    if role == 'ledger':
        # A different table grid or paragraph kind changes how the same printed text is read.
        return {'paragraphs': [{k: p[k] for k in ('id', 'text', 'kind', 'table') if k in p}
                               for p in doc['manuscript'].get('paragraphs', [])],
                'rows': [[r['id'], r['y_true'], r['y_pred']] for r in exp.get('test_rows', [])],
                'train': exp.get('train_ids', [])}
    paragraph_id = {'data': 'P2', 'statistics': 'P3', 'scope': 'P4'}.get(role)
    paragraph = [p for p in doc['manuscript'].get('paragraphs', []) if p['id'] == paragraph_id]
    if role == 'data':
        return {'paragraph': paragraph, 'train_ids': exp.get('train_ids', []), 'test_ids': [x['id'] for x in exp.get('test_rows', [])]}
    if role == 'statistics':
        result = {'paragraph': paragraph, 'rows': exp.get('test_rows', []), 'reported': exp.get('reported_accuracy')}
        # Preserve the legacy dependency digest when no precision was declared.
        if 'reported_accuracy_decimals' in exp:
            result['reported_accuracy_decimals'] = exp['reported_accuracy_decimals']
        return result
    if role == 'scope':
        return {'paragraph': paragraph, 'scope': doc['manuscript'].get('claim_scope'), 'sites': exp.get('sites', []), 'n': len(exp.get('test_rows', []))}
    return {'references': doc.get('references', []), 'paragraphs': doc['manuscript'].get('paragraphs', [])}


def rebuttal(previous, doc=None, response='', *, _roles=None, _mode='offline-rules'):
    validate_rebuttal(previous, response)
    doc = copy.deepcopy(previous['input_snapshot'] if doc is None else doc)
    validate_input(doc)
    changed = digest(doc) != previous['input_hash']
    changed_roles = [r for r in ROLE_NAMES if digest(_role_input(r, doc)) != digest(_role_input(r, previous['input_snapshot']))]
    prior_roles = {r['id']: r for r in previous['roles']}
    # Unaffected roles are reused. Only relevant evidence changes rerun a role;
    # a role the earlier review did not have (it was sealed under schema 1.0) is always computed.
    roles = _roles if _roles is not None else [audit_role(r, copy.deepcopy(doc)) if r in changed_roles or r not in prior_roles
                                               else copy.deepcopy(prior_roles[r]) for r in ROLE_NAMES]
    result = assemble_review(doc, roles, _mode)
    current = {f['id']: f for f in result['findings']}
    checks = {k: v for r in roles for k, v in r['checks'].items()}
    closed = []
    for old in previous['findings']:
        if old['id'] in current:
            continue
        historical = copy.deepcopy(old)
        if checks.get(old['id']) == 'clear':
            historical['status'] = 'resolved'
            historical['resolution'] = '修订材料已通过同一结构化检查；不代表真实实验或全文已获得独立验证。'
            if old['status'] != 'resolved':
                closed.append(old['id'])
        elif old['status'] != 'resolved':
            historical['detail'] += ' 本轮未提供足以关闭此历史工单的证据。'
        current[old['id']] = historical
    result['findings'] = list(current.values())
    result['summary'] = summary(result['findings'])
    result['version'] = previous['version'] + 1
    result['rebuttal'] = {'changed': changed, 'changed_roles': changed_roles, 'response': response,
                         'closed_ids': closed, 'note': '作者说明仅记录，不作为自动关闭问题的证据。'}
    return seal(result, previous['events'], 'targeted-re-review')
