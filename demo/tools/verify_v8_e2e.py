# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Real Playwright End-to-End Verification for LunHeng V8.0 Round 1 Interactive Workspace.

Starts a real isolated local LunHeng HTTP server against a temporary SQLite directory,
drives Chromium across all 4 V8 subtabs + mobile viewport, asserts 0 JS errors,
0 unexpected HTTP 5xx, real API-backed UI state transitions, 0 horizontal overflow,
and saves screenshots + a structured JSON verification receipt.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
from threading import Thread
import time
from typing import Any

DEMO_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = DEMO_ROOT.parent
if str(DEMO_ROOT) not in sys.path:
    sys.path.insert(0, str(DEMO_ROOT))

from playwright.sync_api import sync_playwright
from prototype.server import create_server

SCREENSHOT_DIR = REPO_ROOT / 'release' / 'V8' / 'validation' / 'screenshots'
RECEIPT_PATH = REPO_ROOT / 'release' / 'V8' / 'validation' / 'v8-playwright-e2e-receipt.json'


def main() -> int:
    SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
    tmp = tempfile.TemporaryDirectory(prefix='lh_v8_e2e_')
    db_path = Path(tmp.name) / 'sessions.sqlite3'
    server = create_server(0, 'offline-rules', host='127.0.0.1', db_path=db_path)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f'http://127.0.0.1:{server.server_port}'

    t0 = time.perf_counter()
    page_errors: list[str] = []
    console_errors: list[str] = []
    http_5xx: list[str] = []
    api_calls: list[dict[str, Any]] = []
    checks: dict[str, bool] = {}

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(viewport={'width': 1440, 'height': 900})
            page = context.new_page()

            page.on('pageerror', lambda err: page_errors.append(str(err)))
            page.on('console', lambda msg: console_errors.append(msg.text) if msg.type == 'error' else None)

            def on_response(resp):
                url = resp.url
                status = resp.status
                if '/api/' in url:
                    api_calls.append({'url': url.replace(base, ''), 'status': status})
                if status >= 500:
                    http_5xx.append(f'{status} {url}')

            page.on('response', on_response)

            # 1. Load main app and verify V7 + V8 boot cleanly
            page.goto(base, wait_until='networkidle', timeout=30000)
            page.wait_for_selector('.sidebar .nav[data-tab="research-v8"]', timeout=15000)
            checks['v8_sidebar_nav_present'] = page.locator('.sidebar .nav[data-tab="research-v8"]').is_visible()

            # 2. Click V8 Research Engine tab -> Subtab 1: Open Research Provenance
            page.click('.sidebar .nav[data-tab="research-v8"]')
            page.wait_for_selector('#v8-or-fetch-btn', timeout=15000)
            page.wait_for_selector('.v8-table tbody tr', timeout=15000)
            row_count = page.locator('.v8-table tbody tr').count()
            checks['or_corpus_rows_ge_18'] = row_count >= 18

            # Click PMC13872866 quick sample -> verify open_fulltext card
            page.click('[data-v8-sample-id="PMC13872866"]')
            page.wait_for_selector('#v8-or-fetch-result', timeout=15000)
            pmc_text = page.locator('#v8-or-fetch-result').inner_text()
            checks['or_pmc_open_fulltext_verified'] = ('开放全文' in pmc_text and '可全文核验' in pmc_text)

            # Screenshot Subtab 1 (Open Research)
            page.screenshot(path=str(SCREENSHOT_DIR / '01_v8_open_research.png'), full_page=True)

            # Test SSRF 403 block live via UI chip
            page.click('[data-v8-sample-id="http://127.0.0.1/internal"]')
            page.wait_for_selector('.v8-notice.danger', timeout=15000)
            ssrf_text = page.locator('.v8-notice.danger').first.inner_text()
            checks['or_ssrf_403_ui_blocked'] = ('403' in ssrf_text and '安全策略拦截' in ssrf_text)

            # 3. Subtab 2: Multimodal Scientific Figure Engine V2
            page.click('[data-v8-subtab="multimodal_v2"]')
            page.wait_for_selector('#v8-mm-run-btn', timeout=15000)
            page.wait_for_selector('.v8-stage-rail', timeout=15000)
            # Run a real joint-reasoning conflict case (MMV2-08: bar chart numeric conflict)
            options = page.locator('#v8-mm-case-sel option').evaluate_all('els => els.map(e => e.value)')
            target_mm = 'MMV2-08' if 'MMV2-08' in options else (options[0] if options else 'MMV2-03')
            page.select_option('#v8-mm-case-sel', target_mm)
            page.click('#v8-mm-run-btn')
            page.wait_for_timeout(600)
            mm_body = page.locator('.v8-panel-slot').inner_text()
            checks['mm_v2_provenance_audit_passed'] = ('0 违规通过' in mm_body and 'numeric_conflict' in mm_body)

            # Screenshot Subtab 2 (Multimodal V2 with 5-tier provenance + 5-stage conflict)
            page.screenshot(path=str(SCREENSHOT_DIR / '02_v8_multimodal_v2.png'), full_page=True)

            # Also verify forced portable-stdlib PNG degradation live via UI (MMV2-04)
            portable_case = 'MMV2-04' if 'MMV2-04' in options else target_mm
            page.select_option('#v8-mm-case-sel', portable_case)
            if not page.locator('#v8-mm-portable').is_checked():
                page.check('#v8-mm-portable')
            page.click('#v8-mm-run-btn')
            page.wait_for_timeout(600)
            mm_port_text = page.locator('.v8-panel-slot').inner_text()
            checks['mm_v2_portable_stdlib_live'] = (
                'portable_stdlib_lightweight' in mm_port_text and '0 违规通过' in mm_port_text
            )

            # 4. Subtab 3: Cross-Paper Scientific Evidence Network V2
            page.click('[data-v8-subtab="evidence_network_v2"]')
            page.wait_for_selector('.v8-graph-svg', timeout=15000)
            node_count = page.locator('.v8-graph-node').count()
            checks['net_v2_svg_nodes_rendered'] = node_count >= 5

            # Click first SVG node to trigger expand_node_id
            page.locator('.v8-graph-node').first.click()
            page.wait_for_timeout(500)
            net_text = page.locator('.v8-panel-slot').inner_text()
            checks['net_v2_node_expand_live'] = ('已选中节点详情' in net_text)

            # Screenshot Subtab 3 (8-layer Interactive SVG Network)
            page.screenshot(path=str(SCREENSHOT_DIR / '03_v8_evidence_network_v2.png'), full_page=True)

            # Switch preset to V8-CPN-07 (author-only overlap -> must show 独立性未确认)
            page.select_option('#v8-net-preset-sel', 'V8-CPN-07')
            page.wait_for_timeout(600)
            indep_text = page.locator('.v8-panel-slot').inner_text()
            checks['net_v2_independence_unconfirmed_honesty'] = ('独立性未确认' in indep_text)

            # 5. Subtab 4: Independent Stratified V8 Benchmarks
            page.click('[data-v8-subtab="benchmarks_v8"]')
            page.wait_for_selector('[data-v8-run-suite="all"]', timeout=15000)
            page.wait_for_selector('.v8-table tbody tr', timeout=15000)
            page.click('[data-v8-run-suite="all"]')
            page.wait_for_function(
                "() => !document.querySelector('[data-v8-run-suite=\"all\"]')?.disabled",
                timeout=60000,
            )
            page.wait_for_timeout(400)
            bm_text = page.locator('.v8-panel-slot').inner_text()
            checks['bm_v8_live_run_44_cases'] = (
                '16 / 16' in bm_text and '14 / 14' in bm_text and '39 例' in bm_text
            )
            page.screenshot(path=str(SCREENSHOT_DIR / '04_v8_benchmarks_stratified.png'), full_page=True)

            # Desktop horizontal overflow check
            desktop_overflow = page.evaluate('document.documentElement.scrollWidth - window.innerWidth')
            checks['desktop_zero_overflow'] = desktop_overflow <= 2

            # 6. Mobile viewport responsiveness check (390x844)
            page.set_viewport_size({'width': 390, 'height': 844})
            page.click('[data-v8-subtab="open_research"]')
            page.wait_for_timeout(400)
            mobile_overflow = page.evaluate('document.documentElement.scrollWidth - window.innerWidth')
            checks['mobile_zero_overflow'] = mobile_overflow <= 2
            page.screenshot(path=str(SCREENSHOT_DIR / '05_v8_mobile_390.png'), full_page=False)

            browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
        tmp.cleanup()

    # Filter out the expected intentional SSRF 403 console network message if Chromium logged it
    unexpected_console = [
        m for m in console_errors
        if '403' not in m and 'Forbidden' not in m
    ]
    checks['zero_page_errors'] = len(page_errors) == 0
    checks['zero_unexpected_console_errors'] = len(unexpected_console) == 0
    checks['zero_http_5xx'] = len(http_5xx) == 0

    all_passed = all(checks.values())
    receipt = {
        'schema': 'lunheng.v8-playwright-e2e.v8',
        'elapsed_s': round(time.perf_counter() - t0, 2),
        'all_passed': all_passed,
        'checks': checks,
        'api_calls_observed': len(api_calls),
        'v8_api_routes_hit': sorted({c['url'].split('?')[0] for c in api_calls if '/api/v8/' in c['url']}),
        'page_errors': page_errors,
        'unexpected_console_errors': unexpected_console,
        'http_5xx': http_5xx,
        'screenshots': sorted(p.name for p in SCREENSHOT_DIR.glob('*.png')),
    }
    RECEIPT_PATH.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(receipt, ensure_ascii=False, indent=2))
    return 0 if all_passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
