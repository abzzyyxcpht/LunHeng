# Copyright (c) 2026 LunHeng Team. Apache-2.0.
"""V8 终版真实在线多模型与离线基线对照评测入口。

安全原则：
- 默认仅做零费用就绪检查（`--readiness`），绝不发起任何付费调用；
- 付费执行必须同时显式传入 `--execute` 与 `--consent-external-transmission`；
- 强制要求至少 2 个不同供应商的有效配置，未达标时不调用模型并以非零码退出；
- 复用底层 `run_v7_multi_model_eval` 真实评测器，落盘前自动扫描并阻断 API Key 泄漏。
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
from typing import Any, Callable

DEMO_ROOT = Path(__file__).resolve().parents[1]
WORKTREE_ROOT = DEMO_ROOT.parent
if str(DEMO_ROOT) not in sys.path:
    sys.path.insert(0, str(DEMO_ROOT))

DEFAULT_ONLINE_ORDER = ('deepseek_chat', 'qwen_plus', 'modelarts_deepseek', 'claude_sonnet', 'minimax_flash_single_medium')


def summarize_online_eval(result: dict[str, Any]) -> dict[str, Any]:
    """从底层评测结果提炼核心指标；只有 >=2 个不同供应商真实 completed 才视为完成双供应商对比。"""
    online = result.get('online_results') or {}
    live_completed = [
        r for r in online.values()
        if r.get('status') == 'completed' and r.get('execution_mode') == 'live_online_llm'
    ]
    distinct_providers = sorted({str(r.get('provider')) for r in live_completed if r.get('provider')})
    primary = live_completed[0] if live_completed else None
    tokens_vals = [r.get('total_tokens') for r in live_completed if r.get('total_tokens') is not None]
    cost_vals = [r.get('estimated_cost_usd') for r in live_completed if r.get('estimated_cost_usd') is not None]

    profiles_summary = []
    for r in online.values():
        profiles_summary.append({
            'profile_id': r.get('profile_id'),
            'provider': r.get('provider'),
            'model': r.get('model'),
            'architecture': r.get('architecture'),
            'status': r.get('status'),
            'execution_mode': r.get('execution_mode'),
            'f1': r.get('f1'),
            'task_completion_rate': r.get('task_completion_rate'),
            'citation_accuracy': r.get('citation_accuracy'),
            'hallucination_rate': r.get('hallucination_rate'),
            'p50_latency_ms': r.get('p50_latency_ms'),
            'p95_latency_ms': r.get('p95_latency_ms'),
            'total_tokens': r.get('total_tokens'),
            'cost_usd': r.get('estimated_cost_usd'),
            'cost_is_estimate': r.get('cost_is_estimate'),
            'reason': r.get('reason'),
        })

    offline_baselines = {
        k: {
            'f1': v.get('f1'), 'precision': v.get('precision'), 'recall': v.get('recall'),
            'task_completion_rate': v.get('task_completion_rate'),
            'hallucination_rate': v.get('hallucination_rate'),
            'citation_accuracy': v.get('citation_accuracy'),
        }
        for k, v in (result.get('offline_results') or {}).items()
    }
    return {
        'completed_with_two_providers': len(distinct_providers) >= 2,
        'distinct_completed_provider_count': len(distinct_providers),
        'completed_providers': distinct_providers,
        'execution_source': 'live_online_call' if live_completed else 'none_live_completed',
        'task_completion_rate': primary.get('task_completion_rate') if primary else None,
        'citation_accuracy': primary.get('citation_accuracy') if primary else None,
        'verbatim_quote_hit_rate': primary.get('verbatim_quote_hit_rate') if primary else None,
        'actual_tokens': sum(int(t) for t in tokens_vals) if tokens_vals else None,
        'actual_cost_usd': round(sum(float(c) for c in cost_vals), 6) if cost_vals else None,
        'cost_is_estimate': bool(live_completed[0].get('cost_is_estimate')) if live_completed else None,
        'p95_latency_ms': primary.get('p95_latency_ms') if primary else None,
        'profiles': profiles_summary,
        'offline_baselines': offline_baselines,
    }


def _default_runner(**kwargs):
    from prototype.v7_model_eval import run_v7_multi_model_eval
    return run_v7_multi_model_eval(**kwargs)


def _profile_table(profiles: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    if profiles is not None:
        return profiles
    from prototype.v7_model_eval import list_model_profiles
    return list_model_profiles()


def run_comparison(
    *,
    execute: bool = False,
    consent: bool = False,
    online_profiles: list[str] | None = None,
    repeats: int = 1,
    case_ids: list[str] | None = None,
    out_dir: Path,
    runner_fn: Callable[..., dict[str, Any]] | None = None,
    profiles: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    out_dir = Path(out_dir)
    table = _profile_table(profiles)
    by_pid = {str(p.get('profile_id')): p for p in table}
    selected = list(online_profiles or [])
    if not selected:
        for pid in DEFAULT_ONLINE_ORDER:
            p = by_pid.get(pid)
            if p and p.get('configured') and all(
                str(q.get('provider')) != str(p.get('provider'))
                for q in [by_pid[x] for x in selected if x in by_pid]
            ):
                selected.append(pid)
            if len(selected) >= 2:
                break

    sel_providers = sorted({str(by_pid[pid].get('provider')) for pid in selected if pid in by_pid and by_pid[pid].get('provider')})
    sel_configured_count = sum(1 for pid in selected if pid in by_pid and by_pid[pid].get('configured'))
    readiness = {
        'completed_with_two_providers': False,
        'ready_for_online_comparison': sel_configured_count == len(selected) and len(sel_providers) >= 2,
        'selected_profiles': selected,
        'selected_distinct_providers': sel_providers,
        'configured_profiles_catalog': [
            {'profile_id': p.get('profile_id'), 'provider': p.get('provider'), 'configured': bool(p.get('configured'))}
            for p in table
        ],
        'note': '就绪检查仅读取脱敏配置元数据，0 次模型调用、$0.00 支出。',
    }
    if not execute:
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / 'online_model_readiness.json').write_text(
            json.dumps(readiness, ensure_ascii=False, indent=2), encoding='utf-8'
        )
        return readiness

    if not consent:
        raise PermissionError('拒绝执行：必须显式设置 allow_external_transmission / --consent-external-transmission 授权稿件外发。')
    if len(selected) < 2 or sel_configured_count != len(selected) or len(sel_providers) < 2:
        raise ValueError(
            f'在线对照需至少 2 个不同且已配置供应商；当前选中 {selected}，已配置 {sel_configured_count} 个，'
            f'覆盖供应商 {sel_providers}。未发起任何付费调用。'
        )

    runner = runner_fn or _default_runner
    result = runner(
        online_profiles=selected,
        case_ids=case_ids,
        repeats=max(1, min(int(repeats), 3)),
        allow_external_transmission=True,
        redact_sensitive=True,
        save=False,
        label='V8 终版真实在线多模型与离线基线对照',
    )
    summary = summarize_online_eval(result)
    summary['eval_id'] = result.get('eval_id')
    summary['repeats'] = repeats

    secrets = [
        v for k, v in os.environ.items()
        if len(v or '') >= 8 and k.upper().endswith(('API_KEY', 'API_TOKEN', 'ACCESS_TOKEN'))
    ]
    out_dir.mkdir(parents=True, exist_ok=True)
    receipt_path = out_dir / 'online_model_eval_receipt.json'
    receipt_text = json.dumps(result, ensure_ascii=False, indent=2)
    for secret in secrets:
        receipt_text = receipt_text.replace(secret, '[REDACTED]')
    receipt_path.write_text(receipt_text, encoding='utf-8')

    summary['receipt_path'] = (
        receipt_path.relative_to(WORKTREE_ROOT).as_posix()
        if receipt_path.is_relative_to(WORKTREE_ROOT) else str(receipt_path)
    )
    metrics_path = out_dir / 'v8_final_metrics_summary.json'
    existing = json.loads(metrics_path.read_text(encoding='utf-8')) if metrics_path.is_file() else {}
    existing['online_model'] = summary
    metrics_text = json.dumps(existing, ensure_ascii=False, indent=2)
    for secret in secrets:
        metrics_text = metrics_text.replace(secret, '[REDACTED]')
    metrics_path.write_text(metrics_text, encoding='utf-8')
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute', action='store_true', help='真正执行付费在线调用（缺省仅做零费用就绪检查）')
    parser.add_argument('--consent-external-transmission', action='store_true', help='确认已获授权向外部模型发送脱敏评测样本')
    parser.add_argument('--online-profiles', default='', help='逗号分隔配置 ID，如 deepseek_chat,qwen_plus')
    parser.add_argument('--repeats', type=int, default=1, help='每配置重复轮数（1–3，默认 1 控制成本）')
    parser.add_argument('--out-dir', type=Path, default=DEMO_ROOT / 'evidence' / 'final')
    args = parser.parse_args(argv)
    pids = [p.strip() for p in args.online_profiles.split(',') if p.strip()] or None
    try:
        out = run_comparison(
            execute=args.execute, consent=args.consent_external_transmission,
            online_profiles=pids, repeats=args.repeats, out_dir=args.out_dir,
        )
    except (PermissionError, ValueError) as exc:
        print(f'已阻止付费调用：{exc}', file=sys.stderr)
        return 2
    print(json.dumps(out, ensure_ascii=False, indent=2))
    if args.execute and not out.get('completed_with_two_providers'):
        return 3
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
