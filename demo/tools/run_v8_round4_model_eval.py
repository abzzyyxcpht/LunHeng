# Copyright (c) 2026 LunHeng. Apache-2.0.
"""LunHeng V8 Round 4 — Model Resilience & Online Evaluation Readiness Runner.

Generates `release/V8-Round4/validation/v8-round4-model-eval-receipt.json` by running:
  - Part B1: Multi-Provider Adapter Contract Verification (`audit_model_adapter_contracts`)
  - Part B2: Honest Live Multi-Model Availability Check (`probe_live_model_eval_readiness`)
  - Part B3: All 10 Mandatory Reliable Degradation Scenarios (`run_10_degradation_scenarios_v4`)

Security & Epistemic Guarantees:
  - Zero raw API keys read, printed, or written.
  - Zero external paid calls, zero money spent, zero fabricated live responses/tokens/costs.
  - Refuses to write the receipt if `scan_receipt_for_secret_leaks()` detects any leak.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

DEMO_ROOT = Path(__file__).resolve().parents[1]
WORKTREE_ROOT = DEMO_ROOT.parent
if str(DEMO_ROOT) not in sys.path:
    sys.path.insert(0, str(DEMO_ROOT))

DEFAULT_RECEIPT_PATH = (
    WORKTREE_ROOT / 'release' / 'V8-Round4' / 'validation' / 'v8-round4-model-eval-receipt.json'
)

from prototype.model_resilience_v4 import (  # noqa: E402
    run_v8_round4_model_eval_suite,
    scan_receipt_for_secret_leaks,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description='Run LunHeng V8 Round 4 Model Resilience & Online Eval Readiness Suite.'
    )
    parser.add_argument(
        '--output',
        type=Path,
        default=DEFAULT_RECEIPT_PATH,
        help='Output path for the V8 Round 4 JSON receipt.',
    )
    args = parser.parse_args(argv)
    out_path: Path = args.output.resolve()

    receipt = run_v8_round4_model_eval_suite()
    pre_scan = scan_receipt_for_secret_leaks(receipt)
    if not pre_scan['clean']:
        print('ERROR: Secret leak scan failed before writing receipt; aborting.', file=sys.stderr)
        return 2

    out_path.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(receipt, ensure_ascii=False, indent=2) + '\n'
    tmp_path = out_path.with_suffix(out_path.suffix + '.tmp')
    try:
        tmp_path.write_text(serialized, encoding='utf-8')
        tmp_path.replace(out_path)
    finally:
        tmp_path.unlink(missing_ok=True)

    # Verify persisted JSON on disk is parseable and 100% leak-free.
    reloaded = json.loads(out_path.read_text(encoding='utf-8'))
    disk_scan = scan_receipt_for_secret_leaks(reloaded)
    if not disk_scan['clean']:
        out_path.unlink(missing_ok=True)
        print('ERROR: Persisted receipt failed secret scan and was removed.', file=sys.stderr)
        return 3

    b1 = reloaded['part_b1_adapter_contracts']
    b2 = reloaded['part_b2_live_eval_readiness']
    b3 = reloaded['part_b3_degradation_scenarios']

    print(f'Receipt written: {out_path}')
    print(f'Overall OK: {reloaded["overall_ok"]}')
    print(f'Part B1 Adapter Contracts: {b1["passed_checks"]}/{b1["total_checks"]} PASS ({b1["execution_source"]})')
    print(
        f'Part B2 Live Eval Readiness: {b2["online_comparative_eval_status"]} '
        f'(configured={b2["distinct_configured_providers_count"]}, funded={b2["distinct_funded_providers_count"]}, '
        f'live_calls={b2["live_network_calls_made"]}, money_spent_usd={b2["money_spent_usd"]})'
    )
    print(
        f'Part B3 Degradation Scenarios: {b3["passed_scenarios"]}/{b3["total_scenarios"]} PASS '
        f'({b3["execution_source"]} + {b3["deterministic_track_source"]})'
    )
    for sid in b3['scenario_order']:
        sc = b3['scenarios'][sid]
        print(
            f'  - {sid}: {"PASS" if sc["passed"] else "FAIL"} '
            f'[category={sc["error_category"]}, status={sc["status"]}, '
            f'tokens={sc["actual_tokens"]}, cost={sc["actual_cost_usd"]}]'
        )
    print(f'Secret Leak Scan: clean={disk_scan["clean"]} (findings={disk_scan["findings_count"]})')
    print(f'Receipt SHA-256: {reloaded["integrity"]["receipt_sha256"]}')

    return 0 if (reloaded['overall_ok'] and disk_scan['clean']) else 1


if __name__ == '__main__':
    raise SystemExit(main())
