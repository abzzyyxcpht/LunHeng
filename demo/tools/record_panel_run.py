"""Run the four-role panel once on the bundled sample and keep the envelope.

The envelope is the real output of a live model run, retained so the panel can
be inspected and replayed offline. No result is edited or selected.
"""
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    from prototype.expert_panel import run_expert_panel, verify_envelope
    from prototype.model_adapter import model_status

    status = model_status()
    if not status.get('configured'):
        raise SystemExit('Model credentials are not configured on this machine.')
    document = json.loads((ROOT / 'prototype/data/sample.json').read_text(encoding='utf-8'))
    envelope = run_expert_panel(document)
    if not verify_envelope(envelope, document):
        raise SystemExit('The recorded envelope failed its own replay check.')
    out = ROOT / 'output/DEMO_多角色评审团真实运行记录.json'
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(envelope, ensure_ascii=False, indent=2), encoding='utf-8')
    record = {
        'checked_at_utc': datetime.now(timezone.utc).isoformat(),
        'material': 'prototype/data/sample.json',
        'material_sha256': hashlib.sha256((ROOT / 'prototype/data/sample.json').read_bytes()).hexdigest(),
        'envelope': 'output/DEMO_多角色评审团真实运行记录.json',
        'envelope_sha256': hashlib.sha256(out.read_bytes()).hexdigest(),
        'status': envelope.get('status'),
        'model': envelope.get('model'),
        'model_calls': envelope.get('model_calls'),
        'usage': envelope.get('usage'),
        'total_elapsed_ms': envelope.get('total_elapsed_ms'),
        'findings': len(envelope.get('findings') or []),
        'disagreements': len(envelope.get('disagreements') or []),
        'rejected': len(envelope.get('rejected') or []),
        'replay_verified': True,
        'provider_calls': (envelope.get('model_calls') or {}).get('total', 0),
    }
    (ROOT / 'evidence/panel_run.json').write_text(
        json.dumps(record, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({k: record[k] for k in ('status', 'findings', 'disagreements', 'rejected',
                                             'provider_calls')}, ensure_ascii=False))


if __name__ == '__main__':
    main()
