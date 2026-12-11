"""真实源稿成对评测的执行层；不读取旧合成冻结集。"""
from __future__ import annotations

import hashlib
import socket
import sys
import time
from pathlib import Path
from unittest.mock import patch

from prototype import engine
from prototype.claim_ledger import build_ledger
from prototype.ingest import ingest_document

PROTOCOL = 'real-source-audit-v2'
SOURCE_FILES = (
    'prototype/ingest.py', 'prototype/latex_project.py', 'prototype/latex_import.py',
    'prototype/tables.py', 'prototype/claim_ledger.py', 'prototype/ledger_rules.py',
    'prototype/engine.py', 'tools/real_source_harness.py', 'tools/evaluate_real_sources.py',
)


def file_sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def source_hashes(root):
    paths = [root / name for name in SOURCE_FILES]
    paths += [path for path in (root / 'prototype').rglob('*.py')
              if 'tests' not in path.relative_to(root / 'prototype').parts]
    return {path.relative_to(root).as_posix(): file_sha(path) for path in sorted(set(paths))}


def load_manifest(path):
    document = __import__('json').loads(Path(path).read_text(encoding='utf-8'))
    if document.get('schema') != 'lunheng.real-sources.v1' or document.get('protocol') != PROTOCOL:
        raise ValueError('真实源稿清单的 schema 或协议版本不受支持。')
    if not isinstance(document.get('papers'), list):
        raise ValueError('真实源稿清单缺少 papers。')
    return document


def _location_hits(document, expected):
    mentions = build_ledger(document)['mentions']
    hits = 0
    for target in expected:
        found = any(
            mention.get('status') == 'typed'
            and all(mention.get(key) == target[key] for key in ('role', 'metric', 'split') if key in target)
            and mention.get('span', {}).get('quote') == target['quote']
            and (mention.get('source_location') or {}).get('source_path') == target['source_path']
            and (mention.get('source_location') or {}).get('line_start') == target['line_start']
            for mention in mentions
        )
        hits += found
    return hits


def run_paper(root, paper):
    """执行原稿、机械改动稿、恢复复核及一次确定性重跑。"""
    started = time.monotonic()
    original_path = root / paper['original']
    mutated_path = root / paper['mutated']
    repaired_path = root / paper.get('repaired', paper['original'])
    original = ingest_document(original_path.name, original_path.read_bytes())
    mutated = ingest_document(mutated_path.name, mutated_path.read_bytes())
    repaired_document = ingest_document(repaired_path.name, repaired_path.read_bytes())['document']
    initial = engine.review(original['document'])
    defect = engine.review(mutated['document'])
    target = paper['finding_id']
    detected = [item for item in defect['findings'] if item['id'] == target and item['status'] == 'confirmed']
    mutation = paper['mutation']
    localized = any(
        anchor.get('source_path') == mutation['source_path'] and anchor.get('quote') == mutation['to']
        and ('line_start' not in mutation or anchor.get('source_line_start') == mutation['line_start'])
        for item in detected for anchor in item.get('anchors', [])
    )
    repaired = engine.rebuttal(defect, repaired_document, '提交修复副本，复核目标冲突。')
    closed = False
    repeated = engine.review(ingest_document(original_path.name, original_path.read_bytes())['document'])
    deterministic = engine.digest(engine._result_payload(initial)) == engine.digest(engine._result_payload(repeated))
    expected = paper['expected_locations']
    hits = _location_hits(repaired_document, expected)
    closed = target in repaired['rebuttal']['closed_ids'] and localized and hits == len(expected)
    cells_total = cells_bound = 0
    for paragraph in repaired_document['manuscript']['paragraphs']:
        if paragraph.get('kind') != 'table':
            continue
        table = paragraph['table']
        origins = table.get('source_cells') or []
        for row_index, row in enumerate(table['cells']):
            for column, (start, end) in enumerate(row):
                if end <= start or not paragraph['text'][start:end].strip():
                    continue
                cells_total += 1
                cells_bound += bool(origins and origins[row_index][column])
    if not engine.verify_review(initial) or not engine.verify_review(defect) or not engine.verify_review(repaired):
        raise ValueError(f"真实源稿审计校验失败：{paper['id']}")
    return {
        'id': paper['id'], 'cohort': paper['cohort'], 'imported': True,
        'expected_locations': len(expected), 'location_hits': hits,
        'detected': bool(detected), 'localized': localized, 'closed': closed,
        'deterministic': deterministic, 'unmodified_confirmed': initial['summary']['confirmed'],
        'cells_total': cells_total, 'cells_bound': cells_bound,
        'elapsed_ms': (time.monotonic() - started) * 1000,
        'original': {'file': paper['original'], 'sha256': file_sha(original_path)},
        'mutated': {'file': paper['mutated'], 'sha256': file_sha(mutated_path)},
        'repaired': {'file': paper.get('repaired', paper['original']), 'sha256': file_sha(repaired_path)},
        'original_review': initial, 'mutated_review': defect, 'repaired_review': repaired,
    }


def guarded_run(root, papers):
    """禁止所有外连和模型入口；返回逐案结果与真实调用计数。"""
    calls = {'provider': 0, 'network': 0}

    def forbidden(*args, **kwargs):
        calls['provider'] += 1
        raise AssertionError('真实源稿确定性评测禁止模型调用。')

    def no_network(*args, **kwargs):
        calls['network'] += 1
        raise AssertionError('真实源稿确定性评测禁止网络连接。')

    with (patch('prototype.model_adapter.call_model', forbidden),
          patch('prototype.semantic_review.call_model', forbidden),
          patch('prototype.expert_panel.call_model', forbidden),
          patch('prototype.jiuwen_swarm._request', forbidden),
          patch.object(socket.socket, 'connect', no_network),
          patch.object(socket.socket, 'connect_ex', no_network),
          patch.object(socket, 'create_connection', no_network)):
        records = []
        for paper in papers:
            try:
                records.append(run_paper(root, paper))
            except (ValueError, OSError) as exc:
                records.append({
                    'id': paper['id'], 'cohort': paper['cohort'], 'imported': False,
                    'expected_locations': len(paper['expected_locations']), 'location_hits': 0,
                    'detected': False, 'localized': False, 'closed': False, 'deterministic': False,
                    'unmodified_confirmed': 0, 'error': str(exc),
                    'cells_total': 0, 'cells_bound': 0, 'elapsed_ms': 0,
                })
    return records, calls


def aggregate(records, provider_calls):
    count = len(records)
    expected = sum(record['expected_locations'] for record in records)
    return {
        'papers': count,
        'import_success_rate': sum(record['imported'] for record in records) / count if count else 0.0,
        'location_coverage_rate': sum(record['location_hits'] for record in records) / expected if expected else 0.0,
        'target_detection_rate': sum(record['detected'] for record in records) / count if count else 0.0,
        'localization_hit_rate': sum(record['localized'] for record in records) / count if count else 0.0,
        'correct_close_rate': sum(record['closed'] for record in records) / count if count else 0.0,
        'determinism_rate': sum(record['deterministic'] for record in records) / count if count else 0.0,
        'unmodified_confirmed_findings': sum(record['unmodified_confirmed'] for record in records),
        'provider_calls': provider_calls,
        'cell_source_coverage_rate': (sum(record['cells_bound'] for record in records) /
                                      sum(record['cells_total'] for record in records)
                                      if sum(record['cells_total'] for record in records) else 0.0),
        'wallclock_ms_per_paper': sum(record['elapsed_ms'] for record in records) / count if count else 0.0,
    }
