"""Capture the expert-panel surface using a real recorded panel envelope.

The envelope is taken verbatim from an evidence file produced by an actual
model run; the screenshot therefore shows real output, and the provenance of
that envelope is recorded next to the image.
"""
import hashlib
import json
import sys
import tempfile
import threading
from contextlib import ExitStack, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from playwright.sync_api import sync_playwright
from verify_v4_ui import launch

DEFAULT_SOURCE = 'output/DEMO_多角色评审团真实运行记录.json'


@contextmanager
def offline_server():
    forbidden = []

    def reject(*a, **k):
        forbidden.append('forbidden_provider_entry')
        raise RuntimeError('offline screenshot forbids provider access')

    with ExitStack() as stack:
        status = {'configured': False, 'model': '历史记录回放 · 本轮不联网',
                  'provider': 'offline', 'base_url': '', 'protocol': 'anthropic'}
        stack.enter_context(patch('prototype.model_adapter.model_status', return_value=status))
        stack.enter_context(patch('prototype.model_adapter.key_is_configured', return_value=False))
        for name in ['prototype.key_store.get_api_key', 'prototype.model_adapter.get_api_key',
                     'prototype.model_adapter.Anthropic', 'prototype.model_adapter.DefaultHttpxClient',
                     'prototype.model_adapter.call_model', 'prototype.semantic_review.call_model',
                     'prototype.quality_review.call_model']:
            stack.enter_context(patch(name, side_effect=reject))
        temporary = stack.enter_context(tempfile.TemporaryDirectory(prefix='lunheng-shot-'))
        from prototype.server import create_server
        server = create_server(0, db_path=Path(temporary) / 'sessions.sqlite3')
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            yield f'http://127.0.0.1:{server.server_port}', forbidden
        finally:
            server.shutdown()
            server.server_close()


def pick_envelope(source):
    """Return a recorded panel envelope: a whole envelope, or one case's panel."""
    data = json.loads((ROOT / source).read_text(encoding='utf-8'))
    if isinstance(data, dict) and data.get('schema_version') == 'lunheng.expert-panel.v1':
        return data
    candidates = []
    for case in data.get('cases') or []:
        envelope = (case.get('panel') or {}).get('envelope')
        if isinstance(envelope, dict) and envelope.get('findings'):
            candidates.append(envelope)
    if not candidates:
        for case in data.get('cases') or []:
            envelope = case.get('panel')
            if isinstance(envelope, dict) and envelope.get('findings'):
                candidates.append(envelope)
    if not candidates:
        raise ValueError('no recorded panel envelope with findings in ' + source)
    candidates.sort(key=lambda item: (len(item.get('findings') or []),
                                      len(item.get('disagreements') or [])))
    return candidates[-1]


def main():
    source = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_SOURCE
    envelope = pick_envelope(source)
    out_dir = ROOT / 'assets/ui'
    out_dir.mkdir(parents=True, exist_ok=True)
    image = out_dir / 'panel_review.png'
    with offline_server() as (url, forbidden), sync_playwright() as p:
        browser = launch(p)
        context = browser.new_context(viewport={'width': 1440, 'height': 1000}, device_scale_factor=1.5)
        page = context.new_page()
        page.goto(url)
        page.wait_for_function('state.input && !state.locked')
        page.locator('[data-tab="evidence"]').click()
        page.evaluate('envelope=>{state.panel=envelope;renderPanel();}', envelope)
        page.wait_for_timeout(400)
        # Bound the rendered panel so the figure stays legible inside one report
        # page: role strip, first opinions, preserved disagreements.
        page.evaluate("""() => { const el=document.querySelector('#expert-panel-panel');
            el.style.maxHeight='980px'; el.style.overflow='hidden'; }""")
        page.wait_for_timeout(300)
        page.locator('#expert-panel-panel').screenshot(path=str(image))
        context.close()
        browser.close()
    assert not forbidden, forbidden
    record = {
        'checked_at_utc': datetime.now(timezone.utc).isoformat(),
        'image': 'assets/ui/panel_review.png',
        'image_sha256': hashlib.sha256(image.read_bytes()).hexdigest(),
        'envelope_source': source,
        'envelope_source_sha256': hashlib.sha256((ROOT / source).read_bytes()).hexdigest(),
        'envelope_case_id': envelope.get('case_id') or envelope.get('id'),
        'envelope_status': envelope.get('status'),
        'envelope_model': envelope.get('model'),
        'findings': len(envelope.get('findings') or []),
        'disagreements': len(envelope.get('disagreements') or []),
        'rejected': len(envelope.get('rejected') or []),
        'provider_calls': 0,
        'note': 'The panel envelope is a recorded real model run; the screenshot is '
                'rendered from it with the provider entry blocked.',
    }
    (ROOT / 'evidence/panel_screenshot.json').write_text(
        json.dumps(record, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({k: record[k] for k in ('image', 'findings', 'disagreements', 'rejected')},
                     ensure_ascii=False))


if __name__ == '__main__':
    main()
