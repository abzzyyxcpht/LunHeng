# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Reproducible 12-Act Real Open-Paper Guided Demo Runner for LunHeng V8.0 Round 3 (Section 9.1).

Executes all 4 resilience modes (`normal_offline_deterministic`, `network_degraded`,
`model_unavailable_402`, `fault_recovery_wal`) against real bundled CC BY 4.0 ACL Anthology
paper QASPER (`2021.naacl-main.365.normalized.imported.json`) and writes the verified receipt to:
    release/V8-Round3/validation/v8-round3-12act-demo-receipt.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
from typing import Any

DEMO_ROOT = Path(__file__).resolve().parents[1]
WORKTREE_ROOT = DEMO_ROOT.parent
if str(DEMO_ROOT) not in sys.path:
    sys.path.insert(0, str(DEMO_ROOT))

from prototype.agent_trace_observability_v3 import (
    VALID_DEMO_MODES,
    run_12act_real_paper_demo,
    run_all_4_demo_modes,
)

DEFAULT_RECEIPT_PATH = (
    WORKTREE_ROOT / 'release' / 'V8-Round3' / 'validation' / 'v8-round3-12act-demo-receipt.json'
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description='LunHeng V8.0 Round 3 — 12-Act Real Open-Paper Guided Demo (4 Resilience Modes)',
    )
    parser.add_argument(
        '--paper',
        default='qasper_2021',
        choices=['qasper_2021', 'scifact_2020'],
        help='Bundled CC BY 4.0 ACL Anthology paper ID (default: qasper_2021)',
    )
    parser.add_argument(
        '--mode',
        default='all',
        choices=['all', *VALID_DEMO_MODES],
        help='Run all 4 resilience modes or a single mode (default: all)',
    )
    parser.add_argument(
        '--output',
        default=str(DEFAULT_RECEIPT_PATH),
        help='Path to write JSON validation receipt',
    )
    parser.add_argument(
        '--demo-db',
        default='',
        help='Optional explicit SQLite WAL path for DemoRunRecorder (defaults to isolated temp WAL)',
    )
    args = parser.parse_args(argv)

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    demo_db = Path(args.demo_db) if args.demo_db.strip() else None

    if args.mode == 'all':
        receipt: dict[str, Any] = run_all_4_demo_modes(
            paper_id=args.paper,
            demo_db_path=demo_db,
        )
        ok = bool(receipt.get('all_modes_passed'))
        payload = json.dumps(receipt, ensure_ascii=False, indent=2)
        out_path.write_text(payload, encoding='utf-8')
        receipt_sha = hashlib.sha256(payload.encode('utf-8')).hexdigest()

        print(
            f'LunHeng V8 Round 3 — 12-Act Real Open-Paper Demo ({args.paper}): '
            f'{receipt["passed_modes"]}/{receipt["total_modes"]} modes PASS '
            f'({receipt["total_elapsed_ms"]} ms)'
        )
        for mname, mdata in receipt['modes'].items():
            eff = mdata.get('runtime_efficiency_audit')
            eff_note = ''
            if isinstance(eff, dict):
                ca = eff.get('readonly_hash_cache_audit') or {}
                inc = (eff.get('incremental_recheck_audit') or {}).get('followup_untouched_section_edit') or {}
                eff_note = (
                    f' | cache={ca.get("speedup_factor")}x '
                    f'| carried_forward={inc.get("carried_forward_rules_count")} '
                    f'| eff_ok={eff.get("all_invariants_passed")}'
                )
            print(
                f'  - [{mname}] {mdata["passed_acts"]}/{mdata["total_acts"]} acts PASS '
                f'| status={mdata["status"]} | model={mdata["actual_model_status"]} '
                f'| tokens={mdata["actual_tokens"]} | elapsed={mdata["elapsed_ms"]} ms{eff_note}'
            )
        print(
            f'Demo Ledger Chain: valid={receipt["demo_ledger_chain"]["valid"]} '
            f'(checked={receipt["demo_ledger_chain"]["checked"]})'
        )
        print(f'Receipt saved: {out_path} (SHA-256: {receipt_sha})')
        return 0 if ok else 1

    single = run_12act_real_paper_demo(
        mode=args.mode,
        paper_id=args.paper,
        demo_db_path=demo_db,
    )
    ok = bool(single.get('all_acts_passed'))
    payload = json.dumps(single, ensure_ascii=False, indent=2)
    out_path.write_text(payload, encoding='utf-8')
    print(
        f'LunHeng V8 Round 3 — Single Mode [{args.mode}] ({args.paper}): '
        f'{single["passed_acts"]}/{single["total_acts"]} acts PASS ({single["elapsed_ms"]} ms)'
    )
    print(f'Output saved: {out_path}')
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
