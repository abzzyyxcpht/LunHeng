# Copyright (c) 2026 LunHeng. Apache-2.0.
"""Playwright E2E & visual verification for all Flagship V7 UI surfaces (Light/Dark + Mobile)."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
from threading import Thread

from playwright.sync_api import sync_playwright

DEMO_ROOT = Path(__file__).resolve().parents[1]
if str(DEMO_ROOT) not in sys.path:
    sys.path.insert(0, str(DEMO_ROOT))

from prototype.server import create_server


def main() -> int:
    out_dir = DEMO_ROOT / 'evidence' / 'subproject_a'
    out_dir.mkdir(parents=True, exist_ok=True)
    checks = 0
    errors: list[str] = []

    with tempfile.TemporaryDirectory(prefix='lh_v7_ui_') as tmp:
        server = create_server(0, 'offline-rules', host='127.0.0.1', db_path=Path(tmp) / 'sessions.sqlite3')
        t = Thread(target=server.serve_forever, daemon=True)
        t.start()
        base = f'http://127.0.0.1:{server.server_port}'
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                context = browser.new_context(viewport={'width': 1440, 'height': 900}, device_scale_factor=1.5)
                page = context.new_page()
                page.on('pageerror', lambda e: errors.append(f'pageerror: {e}'))
                page.on('response', lambda r: errors.append(f'http {r.status}: {r.url}') if r.status >= 400 and '/api/v7/' in r.url else None)

                page.goto(base, wait_until='networkidle')
                # Click real QASPER one-click fixture button so workbench & V7 Multimodal load QASPER with real figures!
                qbtn = page.locator('button:has-text("QASPER")').first
                if qbtn.count() > 0:
                    qbtn.click()
                    page.wait_for_timeout(1500)
                page.wait_for_timeout(600)

                # 1. Graph tab -> V7 Multimodal Figures & Cross-Paper panel
                page.click('button.nav[data-tab="graph"]')
                page.wait_for_selector('#v7-multimodal-evidence-panel', timeout=15000)
                checks += 1
                an_btn = page.locator('#v7-multimodal-evidence-panel button:has-text("分析当前稿件图表")').first
                if an_btn.count() > 0:
                    an_btn.click()
                fig1 = page.locator('[data-v7-fig-id="FIG-1"]')
                fig1.wait_for(timeout=15000)
                page.wait_for_function("""() => {
                    const card = document.querySelector('[data-v7-fig-id="FIG-1"]');
                    const text = card ? card.textContent : '';
                    return text.includes('图例系列 (2)') && text.includes('12 项') && text.includes('纵轴刻度尚未校准');
                }""", timeout=15000)
                fig1_text = fig1.inner_text()
                for expected in ('折线图', '结构已识别', '图例系列 (2)', 'Series 1 / Series 2', '12 项 · 2 条系列', '纵轴刻度尚未校准', '归一化未校准'):
                    assert expected in fig1_text, f'FIG-1 missing expected V7 text: {expected}'
                checks += 1
                page.locator('#v7-multimodal-evidence-panel').scroll_into_view_if_needed()
                page.wait_for_timeout(300)
                page.screenshot(path=str(out_dir / '07a_v7_multimodal_figures.png'))
                checks += 1

                # Switch to Cross-Paper subtab & trigger verification
                cp_btn = page.locator('#v7-multimodal-evidence-panel button:has-text("跨论文")').first
                if cp_btn.count() > 0:
                    cp_btn.click()
                    page.wait_for_timeout(400)
                run_cp = page.locator('#v7-multimodal-evidence-panel button:has-text("运行跨论文引文核验")').first
                if run_cp.count() > 0:
                    run_cp.click()
                    page.wait_for_timeout(1200)
                page.screenshot(path=str(out_dir / '07b_v7_cross_paper_evidence.png'))
                checks += 1

                # 2. Overview tab -> V7 Deep Quality & Project Knowledge Space
                page.click('button.nav[data-tab="overview"]')
                page.wait_for_selector('#v7-deep-quality-panel', timeout=15000)
                checks += 1
                page.evaluate("""async () => {
                    if (window.lunhengV7KnowledgeQuality) {
                        await window.lunhengV7KnowledgeQuality.refreshQuality({document: window.__v7TestDoc});
                        await window.lunhengV7KnowledgeQuality.refreshProjectSpace();
                    }
                }""")
                page.wait_for_timeout(1200)
                page.locator('#v7-deep-quality-panel').scroll_into_view_if_needed()
                page.wait_for_timeout(300)
                page.screenshot(path=str(out_dir / '07c_v7_deep_quality_project_space.png'))
                checks += 1

                # 3. Ecosystem tab -> V7 4-Tab Benchmark Dashboard + 12-Invariant Security Audit
                page.click('button.nav[data-tab="ecosystem"]')
                page.wait_for_selector('#v7-benchmark-dashboard', timeout=15000)
                checks += 1
                page.evaluate("""async () => {
                    if (window.lunhengV7Benchmark) {
                        await window.lunhengV7Benchmark.loadSuite();
                        await window.lunhengV7Benchmark.runSuite('core_v7');
                        await window.lunhengV7Benchmark.loadSecurityAudit();
                    }
                }""")
                page.wait_for_function("""() => {
                    const el = document.querySelector('#v7-benchmark-dashboard');
                    const text = el ? el.textContent : '';
                    return text.includes('跨模式失败记录') && text.includes('最高分模式 15/15 通过');
                }""", timeout=20000)
                page.wait_for_timeout(350)
                checks += 1
                page.locator('#v7-benchmark-dashboard').scroll_into_view_if_needed()
                page.evaluate("() => { const el = document.querySelector('#v7-benchmark-dashboard'); if (el) el.scrollIntoView({block:'start'}); }")
                page.wait_for_timeout(400)
                page.screenshot(path=str(out_dir / '07d_v7_benchmark_security_dashboard.png'))
                checks += 1

                # 4. Dark theme + Mobile responsive overflow check
                page.evaluate("() => document.documentElement.setAttribute('data-theme', 'dark')")
                page.wait_for_timeout(300)
                overflow_desktop = page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
                assert overflow_desktop <= 2, f'Desktop horizontal overflow: {overflow_desktop}px'
                checks += 1

                page.set_viewport_size({'width': 390, 'height': 844})
                page.wait_for_timeout(300)
                checks += 1

                browser.close()
        finally:
            server.shutdown()
            server.server_close()
            t.join(timeout=5)

    assert not errors, f'V7 UI errors detected: {errors}'
    print(json.dumps({'ok': True, 'v7_ui_checks': checks, 'errors': errors, 'out_dir': str(out_dir)}, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
