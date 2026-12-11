"""真实浏览器截图矩阵：桌面、移动与实际 deviceScaleFactor。"""
import json
from datetime import datetime, timezone
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from verify_v4_ui import launch
from verify_v5_ui import guarded_server

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'evidence/final/product-upgrade'
ROUTES = ('review', 'evidence', 'counter', 'changes', 'workflow', 'history', 'about', 'graph', 'overview')


def stable(page, route):
    page.evaluate('window.scrollTo(0, 0); if (document.activeElement) document.activeElement.blur()')
    page.wait_for_timeout(450)
    expect(page.locator(f'#{route}-tab')).to_be_visible()


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    errors, checks, matrix = [], [], []
    with guarded_server() as (url, forbidden), sync_playwright() as p:
        browser = launch(p)
        for dpr, width, height in ((1, 1440, 900), (1.25, 1280, 800), (1.5, 960, 640)):
            context = browser.new_context(viewport={'width': width, 'height': height}, device_scale_factor=dpr)
            page = context.new_page()
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto(url)
            page.wait_for_function('state.input !== null && !state.locked')
            page.locator('#run-review').click()
            page.wait_for_function('state.review && !state.locked')
            if dpr == 1:
                metrics = page.evaluate('''() => ({
                  body: parseFloat(getComputedStyle(document.body).fontSize),
                  source: parseFloat(getComputedStyle(document.querySelector('.source-content')).fontSize),
                  finding: parseFloat(getComputedStyle(document.querySelector('.finding p')).fontSize),
                  cover: parseFloat(getComputedStyle(document.querySelector('.cover-copy h1')).fontSize),
                  workTop: document.querySelector('.work-grid').getBoundingClientRect().top + scrollY,
                  proofTop: document.querySelector('#review-proof').getBoundingClientRect().top + scrollY,
                  panelShadow: getComputedStyle(document.querySelector('.work-grid > .panel')).boxShadow,
                })''')
                assert metrics['body'] >= 15, metrics
                assert metrics['source'] >= 16, metrics
                assert metrics['finding'] >= 13.5, metrics
                assert metrics['cover'] <= 32, metrics
                assert metrics['workTop'] < metrics['proofTop'], metrics
                assert metrics['panelShadow'] == 'none', metrics
                chip_heights = page.locator('.cmd-chip:visible span').evaluate_all(
                    '(nodes) => nodes.map(node => node.getBoundingClientRect().height)')
                assert chip_heights and all(0 < height <= 24 for height in chip_heights), chip_heights
                checks.append('editorial_typography_and_manuscript_first_layout')
                checks.append('command_bar_labels_remain_single_line_at_1440')
            for route in ROUTES:
                page.evaluate('(route) => showTab(route, {history:false})', route)
                page.wait_for_timeout(80)
                assert not page.evaluate('document.documentElement.scrollWidth > document.documentElement.clientWidth + 1'), (dpr, route)
                if dpr == 1:
                    if route == 'overview':
                        page.wait_for_selector('#overview-body .coverage-role')
                    if route == 'graph':
                        page.wait_for_selector('#evidence-chain .chain-node')
                    stable(page, route)
                    page.screenshot(path=str(OUT / f'{route}-1440.png'), full_page=True)
            matrix.append({'device_scale_factor': dpr, 'viewport': [width, height], 'routes': len(ROUTES), 'horizontal_overflow': False})
            if dpr == 1:
                page.evaluate('showTab("review", {history:false})')
                stable(page, 'review')
                page.screenshot(path=str(OUT / 'review-1440.png'), full_page=True)
                page.evaluate('showTab("overview", {history:false})')
                page.wait_for_selector('#overview-body .coverage-role')
                stable(page, 'overview')
                page.screenshot(path=str(OUT / 'overview-complete-1440.png'), full_page=True)
                page.evaluate('showTab("graph", {history:false})')
                page.wait_for_selector('#evidence-chain .chain-node')
                stable(page, 'graph')
                page.screenshot(path=str(OUT / 'evidence-chain-1440.png'), full_page=True)
                page.evaluate('showTab("review", {history:false})')
                page.locator('#step-report').click()
                page.wait_for_timeout(650)
                frame = page.locator('#report-preview-frame')
                expect(frame).to_be_visible()
                report_metrics = frame.evaluate('''f => {
                  const d = f.contentDocument;
                  return {font: parseFloat(d.defaultView.getComputedStyle(d.body).fontSize),
                    border: parseFloat(d.defaultView.getComputedStyle(d.querySelector('main')).borderTopWidth)};
                }''')
                assert report_metrics['font'] >= 15, report_metrics
                assert report_metrics['border'] <= 2, report_metrics
                page.screenshot(path=str(OUT / 'report-dialog-1440.png'))
                page.locator('#close-report-preview').click()
                checks.append('report_uses_publication_typography_not_dashboard_chrome')
                page.locator('#open-workspace-assistant').click()
                page.locator('#assistant-prompt').fill('总结当前稿件尚未完成的工作')
                page.locator('#assistant-send').click()
                page.wait_for_selector('.assistant-answer')
                page.wait_for_timeout(250)
                page.screenshot(path=str(OUT / 'assistant-1440.png'))
                page.locator('#close-workspace-assistant').click()
                checks.append('desktop_real_views_and_assistant_captured')
                page.locator('#open-palette').click()
                page.wait_for_timeout(200)
                page.screenshot(path=str(OUT / 'command-palette-1440.png'))
                page.keyboard.press('Escape')
                page.locator('#open-examples').click()
                page.wait_for_timeout(200)
                page.screenshot(path=str(OUT / 'example-catalog-1440.png'))
                page.locator('#close-examples').click()
                page.locator('#show-input').click()
                page.locator('#input-json').fill('{')
                page.locator('#apply-input').click()
                page.wait_for_timeout(150)
                assert page.locator('#notice.error').is_visible()
                page.screenshot(path=str(OUT / 'input-error-1440.png'))
                page.locator('#input-json').fill(page.evaluate('JSON.stringify(state.input)'))
                page.locator('#apply-input').click()
                checks.append('palette_catalog_and_error_state_captured')
            context.close()
        context = browser.new_context(viewport={'width': 390, 'height': 844}, device_scale_factor=1)
        page = context.new_page()
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(url)
        page.wait_for_function('state.input !== null && !state.locked')
        page.locator('#run-review').click()
        page.wait_for_function('state.review && !state.locked')
        for route in ROUTES:
            page.evaluate('(route) => showTab(route, {history:false})', route)
            if route == 'overview':
                page.wait_for_selector('#overview-body .coverage-role')
            if route == 'graph':
                page.wait_for_selector('#evidence-chain .chain-node')
            assert not page.evaluate('document.documentElement.scrollWidth > document.documentElement.clientWidth + 1'), route
        page.evaluate('showTab("review", {history:false})')
        stable(page, 'review')
        page.screenshot(path=str(OUT / 'review-mobile-390.png'), full_page=True)
        matrix.append({'device_scale_factor': 1, 'viewport': [390, 844], 'routes': len(ROUTES), 'horizontal_overflow': False})
        context.close()
        browser.close()
    assert not errors, errors
    assert not forbidden, forbidden
    checks.extend(['actual_dpr_100_125_150_pass_all_routes', 'mobile_390_passes_all_routes', 'no_browser_errors_or_provider_calls'])
    report = {'checked_at_utc': datetime.now(timezone.utc).isoformat(), 'checks': checks,
              'matrix': matrix, 'browser_errors': errors, 'provider_calls': 0}
    (OUT / 'visual-validation.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'checks': len(checks), 'matrix': len(matrix), 'provider_calls': 0}, ensure_ascii=False))


if __name__ == '__main__':
    main()
