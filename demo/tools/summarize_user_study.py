# Copyright (c) 2026 LunHeng Team. Apache-2.0.
"""汇总匿名真实用户研究 CSV（严格排除未同意行，拒绝个人身份列，不补造数据）。"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
import statistics
from typing import Any

DEMO_ROOT = Path(__file__).resolve().parents[1]
WORKTREE_ROOT = DEMO_ROOT.parent
PRIVACY_COLUMNS = {'name', 'email', 'phone', 'student_id', '姓名', '名字', '邮箱', '学号', '手机号', '学校', '单位'}
ALLOWED_COLUMNS = (
    ['participant_id', 'consent', 'discipline_group', 'role_level', 'duration_min', 'assist_count', 'usefulness_1_5', 'trust_q_correct']
    + [f't{i}_done' for i in range(1, 7)]
    + ['misunderstanding_notes', 'open_feedback']
)


def summarize_feedback(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """计算任务完成率、耗时中位数、求助均值、有用性均值与信任校准率。"""
    for row in rows:
        for key in row:
            if str(key).strip().lower() in PRIVACY_COLUMNS and row.get(key):
                raise ValueError(f'发现禁止采集的个人身份字段 `{key}`；用户研究只允许匿名 P 编号。')

    consented = [r for r in rows if str(r.get('consent', '')).strip().lower() == 'yes']
    if not consented:
        return {
            'participants_n': 0, 'status': 'Pending User Study',
            'task_completion_rate': None, 'median_duration_min': None, 'mean_assist_count': None,
            'mean_usefulness_1_5': None, 'trust_calibration_rate': None,
        }

    seen_ids: set[str] = set()
    durations: list[float] = []
    assists: list[float] = []
    usefulness: list[float] = []
    trust_correct: list[int] = []
    completed_tasks = 0
    for r in consented:
        pid = str(r.get('participant_id') or '').strip()
        if not pid:
            raise ValueError('存在缺少匿名 participant_id 的已同意记录。')
        if pid in seen_ids:
            raise ValueError(f'匿名编号 {pid} 重复出现。')
        seen_ids.add(pid)
        dur = float(r['duration_min'])
        use = float(r['usefulness_1_5'])
        tc = int(r['trust_q_correct'])
        if dur <= 0 or dur > 180 or not (1 <= use <= 5) or not (0 <= tc <= 5):
            raise ValueError(f'参与者 {pid} 的数值超出合理区间（耗时/usefulness/trust_q_correct）。')
        done_sum = 0
        for i in range(1, 7):
            v = int(str(r.get(f't{i}_done', '0')).strip())
            if v not in (0, 1):
                raise ValueError(f'参与者 {pid} 的 t{i}_done 只能为 0 或 1。')
            done_sum += v
        assist_val = float(r.get('assist_count') or 0)
        if assist_val < 0 or assist_val != int(assist_val):
            raise ValueError(f'参与者 {pid} 的 assist_count 必须为非负整数。')
        durations.append(dur)
        assists.append(assist_val)
        usefulness.append(use)
        trust_correct.append(tc)
        completed_tasks += done_sum

    n = len(consented)
    return {
        'participants_n': n,
        'status': 'completed_real_user_study',
        'task_completion_rate': round(completed_tasks / (6 * n), 4),
        'median_duration_min': round(float(statistics.median(durations)), 2),
        'mean_assist_count': round(sum(assists) / n, 2),
        'mean_usefulness_1_5': round(sum(usefulness) / n, 2),
        'trust_calibration_rate': round(sum(trust_correct) / (5 * n), 4),
    }


def write_study_outputs(rows: list[dict[str, Any]], out_dir: Path) -> dict[str, Any]:
    """写入匿名汇总 JSON、去标识 CSV 并合并到终版指标摘要供文档生成器读取。"""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    summary = summarize_feedback(rows)
    clean_rows = [
        {k: r.get(k, '') for k in ALLOWED_COLUMNS}
        for r in rows if str(r.get('consent', '')).strip().lower() == 'yes'
    ]
    csv_path = out_dir / 'user_study_anonymized.csv'
    with csv_path.open('w', newline='', encoding='utf-8-sig') as f:
        writer = csv.DictWriter(f, fieldnames=list(ALLOWED_COLUMNS))
        writer.writeheader()
        writer.writerows(clean_rows)

    summary_json_path = out_dir / 'user_study_summary.json'
    summary['receipt_path'] = (
        summary_json_path.relative_to(WORKTREE_ROOT).as_posix()
        if summary_json_path.is_relative_to(WORKTREE_ROOT) else str(summary_json_path)
    )
    summary_json_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')

    metrics_path = out_dir / 'v8_final_metrics_summary.json'
    metrics = json.loads(metrics_path.read_text(encoding='utf-8')) if metrics_path.is_file() else {}
    metrics['user_study'] = summary
    metrics_path.write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding='utf-8')
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--csv', type=Path, required=True, help='填写后的匿名 CSV 路径')
    parser.add_argument('--out-dir', type=Path, default=DEMO_ROOT / 'evidence' / 'final')
    args = parser.parse_args(argv)
    with args.csv.open('r', encoding='utf-8-sig', newline='') as f:
        rows = list(csv.DictReader(f))
    summary = write_study_outputs(rows, args.out_dir)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
