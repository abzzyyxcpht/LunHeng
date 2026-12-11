"""运行真实多文件源稿评测，冻结数据/源码并拒绝覆盖历史输出。"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.real_source_harness import (aggregate, file_sha, guarded_run, load_manifest,
                                       source_hashes)

DEFAULT_MANIFEST = ROOT / 'prototype/data/real_sources/manifest.json'
FREEZE_SCHEMA = 'lunheng.real-sources-freeze.v2'
EVIDENCE_SCHEMA = 'lunheng.real-sources-evidence.v2'


def _now():
    return datetime.now(timezone.utc).isoformat()


def _write_new(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with Path(path).open('x', encoding='utf-8') as stream:
        stream.write(json.dumps(value, ensure_ascii=False, indent=2) + '\n')


def _freeze_document(manifest, manifest_path, cohorts):
    document = load_manifest(manifest_path)
    selected = [paper for paper in document['papers'] if paper['cohort'] in cohorts]
    if not selected:
        raise ValueError('所选真实源稿分组为空。')
    root = manifest_path.parent
    archives = {}
    for paper in selected:
        for field in ('original', 'mutated', 'repaired'):
            name = paper.get(field, paper['original']) if field == 'repaired' else paper[field]
            archives[name] = file_sha(root / name)
    return {
        'schema': FREEZE_SCHEMA, 'protocol': document['protocol'], 'cohorts': sorted(cohorts),
        'manifest': str(manifest_path.resolve()), 'manifest_sha256': file_sha(manifest_path),
        'archives': archives, 'source_sha256': source_hashes(ROOT),
        'runtime': {'python': sys.version},
    }


def create_freeze(cohorts, freeze, *, manifest=DEFAULT_MANIFEST):
    """在独立步骤创建冻结记录；已有冻结永不覆盖。"""
    freeze = Path(freeze)
    if freeze.exists():
        raise FileExistsError('冻结文件已存在：' + str(freeze))
    value = {**_freeze_document(manifest, Path(manifest), cohorts), 'frozen_at_utc': _now()}
    _write_new(freeze, value)
    return value


def _history(manifest):
    path = Path(manifest).parent / 'evaluation_runs.json'
    if not path.is_file():
        return []
    value = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(value, list):
        raise ValueError('真实源稿执行索引损坏。')
    return value


def _record_execution(manifest, output, result):
    path = Path(manifest).parent / 'evaluation_runs.json'
    history = _history(manifest)
    digest = file_sha(output)
    run_id = digest[:16]
    supersedes = [entry['run_id'] for entry in history
                  if entry.get('cohorts') == result['cohorts']
                  and entry.get('source_sha256') != result['source_sha256']]
    for entry in history:
        if entry.get('run_id') in supersedes:
            entry['superseded_by'] = run_id
    history.append({'run_id': run_id, 'file': Path(output).name, 'sha256': digest,
                    'cohorts': result['cohorts'], 'source_sha256': result['freeze']['source_sha256'],
                    'supersedes': supersedes, 'superseded_by': None})
    temporary = path.with_suffix('.json.tmp')
    temporary.write_text(json.dumps(history, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    os.replace(temporary, path)
    return supersedes


def evaluate(cohorts: tuple[str, ...], output: Path, freeze: Path | None, *, manifest=DEFAULT_MANIFEST):
    """执行真实评测；已有冻结必须一致，已有输出绝不覆盖。"""
    output = Path(output)
    manifest = Path(manifest)
    if output.exists():
        raise FileExistsError('拒绝覆盖真实源稿评测输出：' + str(output))
    if 'holdout' in cohorts and (freeze is None or not Path(freeze).is_file()):
        raise ValueError('冻结组必须提供预先存在的冻结文件；请先用 freeze-only 创建。')
    started = _now()
    current = _freeze_document(manifest, manifest, cohorts)
    if freeze is not None:
        freeze = Path(freeze)
        if freeze.exists():
            existing = json.loads(freeze.read_text(encoding='utf-8'))
            comparable = ('schema', 'protocol', 'cohorts', 'manifest_sha256', 'archives', 'source_sha256')
            if any(existing.get(key) != current.get(key) for key in comparable):
                raise ValueError('冻结文件与当前数据、协议或源码不一致。')
            frozen = existing
        else:
            frozen = {**current, 'frozen_at_utc': _now()}
            _write_new(freeze, frozen)
    else:
        frozen = None
    document = load_manifest(manifest)
    papers = [paper for paper in document['papers'] if paper['cohort'] in cohorts]
    records, calls = guarded_run(manifest.parent, papers)
    history = _history(manifest)
    supersedes = [entry['run_id'] for entry in history
                  if entry.get('cohorts') == sorted(cohorts)
                  and entry.get('source_sha256') != current['source_sha256']]
    result = {
        'schema': EVIDENCE_SCHEMA, 'protocol': document['protocol'],
        'started_at_utc': started, 'completed_at_utc': _now(), 'cohorts': sorted(cohorts),
        'tuning_on_frozen_set': False if 'holdout' not in cohorts else None,
        'measurement_note': ('开发组测量' if 'holdout' not in cohorts else
                             '冻结组执行记录；是否构成重复测量须结合历史索引判断，不硬编码否定调参。'),
        'dataset': {'manifest': str(manifest.resolve()), 'papers': len(records)},
        'freeze': frozen, 'source_sha256': current['source_sha256'], 'supersedes': supersedes,
        'metrics': aggregate(records, calls['provider']),
        'network': {'policy': 'all socket connections disabled', 'blocked_attempts': calls['network']},
        'execution_history': history,
        'cases': records,
        'limitations': [
            '真实原稿仅称未修改对照，不表示经专家确认无科学错误。',
            '目标缺陷来自明确标注的机械改动副本，不是原论文自然错误。',
            '结果描述本机、当前规则与所选语料，不推断真实作者收益或总体科研质量。',
        ],
    }
    _write_new(output, result)
    _record_execution(manifest, output, result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cohort', choices=('dev', 'holdout'), action='append', required=True)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--freeze', type=Path)
    parser.add_argument('--freeze-only', action='store_true')
    parser.add_argument('--manifest', type=Path, default=DEFAULT_MANIFEST)
    args = parser.parse_args()
    if args.freeze_only:
        if not args.freeze:
            parser.error('--freeze-only 需要 --freeze')
        result = create_freeze(tuple(args.cohort), args.freeze, manifest=args.manifest)
        print(json.dumps({'freeze': str(args.freeze), 'created': True}, ensure_ascii=False))
        return
    if not args.output:
        parser.error('正式测量需要 --output')
    result = evaluate(tuple(args.cohort), args.output, args.freeze, manifest=args.manifest)
    print(json.dumps(result['metrics'], ensure_ascii=False))


if __name__ == '__main__':
    main()
