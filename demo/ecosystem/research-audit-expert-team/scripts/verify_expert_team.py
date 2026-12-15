# Copyright (c) 2026 LunHeng Team. Apache-2.0.
"""Offline contract verification for Research Audit Expert Team."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path

TEAM_DIR = Path(__file__).resolve().parents[1]


def verify_team() -> dict:
    team = json.loads((TEAM_DIR / 'team.json').read_text(encoding='utf-8'))
    schema = json.loads((TEAM_DIR / 'schemas' / 'blind_review.schema.json').read_text(encoding='utf-8'))
    track_a = team['tracks']['track_a_deterministic']
    track_b = team['tracks']['track_b_semantic_blind_swarm']
    assert len(track_a['specialists']) == 5
    assert len(track_b['specialists']) == 4
    assert track_a['can_auto_close_by_llm'] is False
    assert track_b['can_auto_close_track_a'] is False
    assert track_b['blind_isolation'] is True
    assert track_b['verbatim_gate_required'] is True
    assert team['governance']['forbid_majority_override'] is True
    assert team['governance']['human_wal_pause_required'] is True
    assert 'quote' in schema['properties']['findings']['items']['required']
    assert 'paragraph_id' in schema['properties']['findings']['items']['required']
    for sp in track_b['specialists']:
        assert sp.get('system_prompt') and 'quote' in sp['system_prompt'] or '逐字' in sp['system_prompt']
    assert team['version'] == '2.0.0'
    assert team['governance']['v7_security_boundaries']['ocr_untrusted_provenance'] == 'image_estimated_value'
    assert team['governance']['v7_security_boundaries']['paywall_bypass_forbidden'] is True
    return {
        'schema': 'openjiuwen.expert-team-verification.v2',
        'expert_team': team['id'],
        'version': team['version'],
        'verified_at_utc': datetime.now(timezone.utc).isoformat(),
        'track_a_specialists': len(track_a['specialists']),
        'track_b_specialists': len(track_b['specialists']),
        'verbatim_gate_required': True,
        'one_vote_veto_enforced': True,
        'llm_cannot_close_deterministic': True,
        'ok': True,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=None)
    args = parser.parse_args()
    result = verify_team()
    text = json.dumps(result, ensure_ascii=False, indent=2) + '\n'
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding='utf-8')
    print(text, end='')


if __name__ == '__main__':
    main()
