"""Deterministic statements about supplied rows, never scientific truth labels.

IDs identify calculations; hashes bind the exact input and full source arrays.
Recompute to validate a transported bundle. No timestamps, randomness, model
calls, network access, or caller-owned mutable objects enter the output.
"""
from __future__ import annotations

import copy

from .engine import compare_reported_accuracy, digest, validate_input
from .json_values import transport_numbers

SCHEMA_VERSION = 'lunheng.computed-facts.v1'
MAX_FACT_IDS = 6


def _fraction(numerator, denominator):
    return {'exact_fraction': f'{numerator}/{denominator}' if denominator else None,
            'ratio': numerator / denominator if denominator else None,
            'percent': 100 * numerator / denominator if denominator else None}


def compute_facts(doc):
    """Compute the complete, reproducible fact bundle without modifying doc."""
    validate_input(doc)
    experiment = doc['experiment']
    rows, train = experiment.get('test_rows', []), experiment.get('train_ids', [])
    correct, total = sum(r['y_true'] == r['y_pred'] for r in rows), len(rows)
    row_source = {'path': 'experiment.test_rows', 'fields': ['id', 'y_true', 'y_pred'],
                  'row_count': total, 'rows_hash': digest(rows), 'selection': 'all submitted rows, no sampling'}
    facts = [{'id': 'accuracy', 'correct_count': correct, 'total_count': total,
              **_fraction(correct, total), 'evidence': copy.deepcopy(row_source)}]
    for label in (0, 1):
        tp = sum(r['y_true'] == label and r['y_pred'] == label for r in rows)
        fn = sum(r['y_true'] == label and r['y_pred'] != label for r in rows)
        fp = sum(r['y_true'] != label and r['y_pred'] == label for r in rows)
        tn = total - tp - fn - fp
        facts.append({'id': f'confusion.label.{label}', 'label': label,
                      'true_positive': tp, 'false_positive': fp, 'false_negative': fn, 'true_negative': tn,
                      'support_count': tp + fn, 'predicted_count': tp + fp,
                      'recall': _fraction(tp, tp + fn), 'evidence': copy.deepcopy(row_source)})
    overlap = sorted(set(train) & {row['id'] for row in rows})
    facts.append({'id': 'split.overlap', 'train_count': len(train), 'test_count': total,
                  'overlap_count': len(overlap), 'overlap_sample': overlap[:10], 'overlap_hash': digest(overlap),
                  'sample_limit': 10, 'sample_truncated': len(overlap) > 10,
                  'status': 'unverified' if not train or not rows else ('confirmed' if overlap else 'clear'),
                  'evidence': {'test_rows': copy.deepcopy(row_source),
                               'train_ids': {'path': 'experiment.train_ids', 'fields': ['id'],
                                             'row_count': len(train), 'rows_hash': digest(train)},
                               'operation': 'sorted unique exact-id intersection; does not detect near duplicates'}})
    facts.append({'id': 'accuracy.reported_comparison',
                  **compare_reported_accuracy(correct, total, experiment.get('reported_accuracy'),
                                              experiment.get('reported_accuracy_decimals')),
                  'evidence': {'test_rows': copy.deepcopy(row_source),
                               'reported_path': 'experiment.reported_accuracy',
                               'precision_path': 'experiment.reported_accuracy_decimals'}})
    result = {'schema_version': SCHEMA_VERSION, 'input_hash': digest(doc), 'facts': facts,
              'boundary': '仅由当前上传记录确定性计算；不验证数据真实性、全文覆盖、统计显著性或科学结论。'}
    result=transport_numbers(result)
    result['facts_hash'] = digest(result)
    return result


def computed_facts_digest(bundle):
    """Prompt projection: all computed values, one binding, no repeated sources.

    Full source specifications remain in the exported bundle; the unchanged
    document is included once in the prompt. The full-bundle hash binds both.
    """
    return {'schema_version': bundle['schema_version'], 'input_hash': bundle['input_hash'],
            'facts_hash': bundle['facts_hash'], 'boundary': bundle['boundary'],
            'facts': [{key: copy.deepcopy(value) for key, value in fact.items() if key != 'evidence'}
                      for fact in bundle['facts']]}


def validate_computed_facts(doc, bundle):
    """Reject altered computations even if a caller recalculates their hashes."""
    expected = compute_facts(doc)
    if not isinstance(bundle, dict) or digest(bundle) != digest(expected):
        raise ValueError('计算事实与当前材料逐行复算不一致')
    return expected


def validate_fact_ids(fact_ids, bundle):
    if (not isinstance(fact_ids, list) or len(fact_ids) > MAX_FACT_IDS
            or any(not isinstance(value, str) for value in fact_ids)
            or len(set(fact_ids)) != len(fact_ids)
            or not set(fact_ids) <= {fact['id'] for fact in bundle['facts']}):
        raise ValueError('fact_ids 必须为当前计算事实中的唯一ID数组，最多6项')
    return fact_ids
