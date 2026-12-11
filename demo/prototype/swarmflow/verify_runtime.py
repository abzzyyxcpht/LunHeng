"""Reproduce the real offline SwarmFlow pause/resume evidence on synthetic data."""
import argparse
import copy
import hashlib
import json
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from prototype import engine
from prototype.jiuwen_swarm import WorkSwarmRunner, runtime_status


def verify():
    runtime = runtime_status()
    if not runtime.get('available'):
        raise RuntimeError('A real installed WorkSwarm environment is required.')
    cases = []
    for name, revise in [('explanation_only', False), ('metric_correction', True)]:
        with tempfile.TemporaryDirectory(prefix='lunheng-sw-verification-') as temporary:
            runner = WorkSwarmRunner(storage_root=temporary)
            document = engine.sample_input()
            first = runner.start(document)
            assert first['status'] == 'awaiting_author'
            assert engine.verify_review(first['review'])
            run_folder = Path(temporary) / first['run_id']
            pause_wal = (run_folder / 'journal.json.wal').read_text(encoding='utf-8')
            revised = copy.deepcopy(document)
            if revise:
                revised['experiment']['reported_accuracy'] = 0.75
            # A new adapter/worker after the pause demonstrates process restart.
            restored = WorkSwarmRunner(storage_root=temporary)
            last = restored.resume(first['run_id'], first['pending']['correlation_id'],
                                   '合成核验示例：纠正报告值。' if revise else '合成核验示例：仅补充作者说明，材料未改变。',
                                   document=revised)
            assert last['status'] == 'completed'
            assert engine.verify_review(last['review'])
            assert last['review']['rebuttal']['closed_ids'] == (['statistics.accuracy'] if revise else [])
            assert last['history'][0] == first['review']
            cases.append({'case': name, 'source': 'bundled-synthetic-records',
                          'input': document, 'revision': revised, 'start': first, 'completed': last,
                          'native_pause_wal': [json.loads(line) for line in pause_wal.splitlines() if line.strip()],
                          'native_final_journal': [json.loads(line) for line in (run_folder / 'journal.json').read_text(encoding='utf-8').splitlines() if line.strip()]})
    source = Path(__file__).resolve().parents[2]
    paths = ['jiuwen_swarm.py', 'swarm_worker.py', 'swarmflow/lunheng_review_flow.py', 'swarmflow/verify_runtime.py']
    return {'schema_version': 'lunheng.workswarm.validation.v1',
            'checked_at_utc': datetime.now(timezone.utc).isoformat(),
            'runtime': runtime, 'passed': True, 'cases': cases,
            'model_calls': 0,
            'scope': '真实 SwarmFlow 编排与确定性规则工具；合成材料，不评估模型审稿质量或用户收益。',
            'source_sha256': {name: hashlib.sha256((source / 'prototype' / name).read_bytes()).hexdigest() for name in paths}}


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', default='evidence/workswarm_runtime_validation.json')
    args = parser.parse_args()
    report = verify()
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'passed': report['passed'], 'cases': len(report['cases']), 'model_calls': 0, 'output': str(output)}))
