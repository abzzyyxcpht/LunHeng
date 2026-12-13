"""Offline self-test for ScientificReproducibilityExpert (zero external network, zero API keys).

Verifies:
1. Exact rational confusion-matrix recomputation (`fractions.Fraction`) for accuracy,
   precision, recall, F1, and specificity — both rounding-interval match and mismatch detection.
2. Sample split & total conservation checker — conserved pass, missing-sample gap,
   excess/double-count anomaly, and explicit overlap leakage detection.
3. Qualifier-aware scope disambiguation on CASIMIR `large test (3,733)` vs `small test (1,062)`
   plus `dev`/`test`, `train`/`validation`, `full`/`subset`, and negative control.
4. Expert profile contract (`persona`, `system_prompt`, `rubric`, `epistemic_boundaries`).
5. Native `openjiuwen.core.foundation.tool.LocalFunction` export & live `asyncio.run(tool.invoke(...))`
   across all 3 exported tools.
"""
from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

ASSET_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ASSET_ROOT))

from reproducibility_expert import (
    build_openjiuwen_expert_tools,
    detect_subset_qualifiers,
    get_expert_profile,
    recompute_confusion_metrics,
    verify_split_conservation,
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        '--output',
        type=Path,
        default=ASSET_ROOT.parents[1] / 'evidence' / 'ecosystem' / 'expert_verification.json',
    )
    args = parser.parse_args()

    # 1. Confusion matrix exact rational match (including honest half-ULP rounding)
    # tp=85, fp=5, tn=95, fn=15 -> acc=9/10 (90.0%), prec=17/18 (94.4444%), rec=17/20 (85.0%),
    # f1=17/19 (89.4737%), spec=19/20 (95.0%)
    cm_match = recompute_confusion_metrics(
        85, 5, 95, 15,
        reported={
            'accuracy': '90.0%',
            'precision': '94.4%',
            'recall': '85.0%',
            'f1': '89.5%',
            'specificity': '95.0%',
        },
    )
    assert cm_match['status'] == 'match' and cm_match['ok'] is True, cm_match
    assert cm_match['metrics']['accuracy']['exact_fraction'] == '9/10'
    assert cm_match['metrics']['precision']['exact_fraction'] == '17/18'
    assert cm_match['metrics']['f1']['exact_fraction'] == '17/19'
    assert cm_match['metrics']['specificity']['exact_fraction'] == '19/20'
    assert len(cm_match['digest']) == 64

    # 2. Confusion matrix rounding-interval mismatch detection
    # 89.4737% rounds to 89.5%, NOT 89.4% (diff 0.0737% > 0.05%); and 92.4% vs 91.4%
    cm_mismatch = recompute_confusion_metrics(
        85, 5, 95, 15,
        reported={'accuracy': '92.4%', 'f1': '89.4%'},
    )
    assert cm_mismatch['status'] == 'mismatch' and cm_mismatch['ok'] is False, cm_mismatch
    assert set(cm_mismatch['mismatched_metrics']) == {'accuracy', 'f1'}, cm_mismatch

    # 3. Sample split conservation: pass, missing samples, excess/overlap, explicit leak
    split_ok = verify_split_conservation({'train': 800, 'validation': 100, 'test': 100}, 1000)
    assert split_ok['conserved'] is True and split_ok['status'] == 'conserved', split_ok
    assert split_ok['split_proportions']['train']['exact_fraction'] == '4/5'

    split_missing = verify_split_conservation({'train': 780, 'validation': 100, 'test': 100}, 1000)
    assert split_missing['conserved'] is False and split_missing['anomaly'] == 'missing_samples', split_missing
    assert split_missing['missing_count'] == 20

    split_excess = verify_split_conservation({'train': 825, 'validation': 100, 'test': 100}, 1000)
    assert split_excess['conserved'] is False and split_excess['anomaly'] == 'excess_or_overlap', split_excess
    assert split_excess['excess_count'] == 25

    split_leak = verify_split_conservation({'train': 800, 'test': 200}, 1000, overlap_count=12)
    assert split_leak['conserved'] is False and split_leak['status'] == 'overlap_detected', split_leak
    assert split_leak['effective_unique_estimate'] == 988

    # 4. Qualifier-aware scope disambiguation (CASIMIR large test 3,733 vs small test 1,062)
    casimir_text = (
        'In CASIMIR (PG1-P63), we evaluate summarization models on both the '
        'large test (3,733) split and the small test (1,062) split to compare '
        'coarse and fine-grained author revisions.'
    )
    q_casimir = detect_subset_qualifiers(casimir_text)
    assert q_casimir['has_paired_qualifiers'] is True, q_casimir
    assert q_casimir['suppress_naive_count_conflict'] is True
    scale_pair = next((p for p in q_casimir['paired_qualifiers'] if p['group'] == 'scale'), None)
    assert scale_pair is not None and scale_pair['pair'] == ['large', 'small'], q_casimir
    assert scale_pair['associated_numbers']['large'] == [3733], scale_pair
    assert scale_pair['associated_numbers']['small'] == [1062], scale_pair
    assert scale_pair['distinct_counts_detected'] is True

    q_other = detect_subset_qualifiers(
        'Models are tuned on dev (500) and evaluated on test (1,200); '
        'from the full corpus (12,000) we inspect an annotated subset (1,500), '
        'while train (8,000) and validation (1,000) remain disjoint.'
    )
    pair_keys = {(p['group'], tuple(p['pair'])) for p in q_other['paired_qualifiers']}
    assert ('partition', ('dev', 'test')) in pair_keys, pair_keys
    assert ('partition', ('train', 'validation')) in pair_keys, pair_keys
    assert ('coverage', ('full', 'subset')) in pair_keys, pair_keys

    q_plain = detect_subset_qualifiers('Our classifier reaches 91.4% accuracy on 500 clinical records.')
    assert q_plain['has_paired_qualifiers'] is False and q_plain['suppress_naive_count_conflict'] is False

    # 5. Expert profile contract
    profile = get_expert_profile()
    assert profile['id'] == 'scientific-reproducibility-expert'
    assert profile['kind'] == 'expert'
    assert len(profile['rubric']) >= 3
    assert len(profile['epistemic_boundaries']) >= 3
    assert profile['exported_tools'] == [
        'recompute_confusion_metrics',
        'verify_split_conservation',
        'detect_subset_qualifiers',
    ]

    # 6. Native openjiuwen.core.foundation.tool.LocalFunction export & live async invoke()
    tools = build_openjiuwen_expert_tools()
    tool_names = [t.card.name for t in tools]
    assert tool_names == [
        'recompute_confusion_metrics',
        'verify_split_conservation',
        'detect_subset_qualifiers',
    ], tool_names

    t_cm, t_split, t_qual = tools
    live_cm = asyncio.run(
        t_cm.invoke({'tp': 914, 'fp': 43, 'tn': 0, 'fn': 43, 'reported': {'accuracy': '92.4%'}})
    )
    assert live_cm['status'] == 'mismatch' and 'accuracy' in live_cm['mismatched_metrics'], live_cm

    live_split = asyncio.run(
        t_split.invoke({'splits': {'train': 700, 'val': 150, 'test': 150}, 'reported_total': 1000})
    )
    assert live_split['conserved'] is True and live_split['status'] == 'conserved', live_split

    live_qual = asyncio.run(
        t_qual.invoke({'text': 'We evaluate on large test (3,733) and small test (1,062).'})
    )
    assert live_qual['suppress_naive_count_conflict'] is True, live_qual

    # 7. Verify expert.json manifest consistency
    manifest = json.loads((ASSET_ROOT / 'expert.json').read_text(encoding='utf-8'))
    assert manifest['name'] == 'scientific-reproducibility-expert'
    assert manifest['kind'] == 'expert'
    assert manifest['exported_tools'] == tool_names

    report = {
        'ok': True,
        'asset': 'scientific-reproducibility-expert',
        'kind': 'expert',
        'verified_at_utc': datetime.now(timezone.utc).isoformat(),
        'external_network_calls': 0,
        'checks': {
            'confusion_matrix_match': {
                'status': cm_match['status'],
                'accuracy_exact': cm_match['metrics']['accuracy']['exact_fraction'],
                'f1_exact': cm_match['metrics']['f1']['exact_fraction'],
            },
            'confusion_matrix_mismatch_detected': cm_mismatch['mismatched_metrics'],
            'split_conservation_pass': split_ok['conserved'],
            'split_missing_detected': split_missing['missing_count'],
            'split_excess_detected': split_excess['excess_count'],
            'split_explicit_leak_detected': split_leak['status'] == 'overlap_detected',
            'casimir_qualifier_disambiguation': {
                'pair': scale_pair['pair'],
                'associated_numbers': scale_pair['associated_numbers'],
                'suppress_naive_count_conflict': q_casimir['suppress_naive_count_conflict'],
            },
            'other_paired_qualifiers_count': len(q_other['paired_qualifiers']),
            'plain_text_false_suppression_avoided': not q_plain['suppress_naive_count_conflict'],
            'openjiuwen_tools_exported': tool_names,
            'openjiuwen_live_invoke_passed': True,
        },
    }

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False))


if __name__ == '__main__':
    main()
