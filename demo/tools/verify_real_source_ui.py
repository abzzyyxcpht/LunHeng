"""真实浏览器验收多文件源稿的上传、核查、来源与修订闭环。"""
import argparse
import json
from pathlib import Path
import sys
import tempfile
from threading import Thread

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from prototype.server import create_server
PROJECT = ROOT / 'prototype/data/real_sources/dev/2105-03011'


def verify(report):
    with tempfile.TemporaryDirectory(prefix='lunheng-real-source-ui-') as folder:
        server = create_server(0, 'offline-rules', db_path=Path(folder) / 'sessions.sqlite3')
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        errors, model_requests = [], []
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(channel='chrome', headless=True)
                try:
                    page = browser.new_page(viewport={'width': 1440, 'height': 960})
                    page.on('pageerror', lambda error: errors.append(str(error)))
                    page.on('request', lambda request: model_requests.append(request.url)
                            if request.url.endswith(('/api/semantic', '/api/expert-panel', '/api/claim-extraction')) else None)
                    page.goto(f'http://127.0.0.1:{server.server_port}')
                    page.locator('#import-document').set_input_files(str(PROJECT / 'mutated.zip'))
                    expect(page.locator('#review-title')).to_have_text(
                        'A Dataset of Information-Seeking Questions and Answers Anchored in Research Papers')
                    page.locator('#run-review').click()
                    expect(page.locator('#confirmed')).to_have_text('1')
                    finding = page.locator('[data-finding="ledger.table_conflict.accuracy.test.auditprobe"]')
                    if not finding.locator('details').evaluate('(details) => details.open'):
                        finding.locator('summary').click()
                    finding.locator('[data-anchor]').nth(0).click()
                    expect(page.locator('#review-tab')).to_contain_text('第 10 行')
                    finding.locator('[data-anchor]').nth(1).click()
                    expect(page.locator('#review-tab')).to_contain_text('lh_audit_probe.tex')
                    expect(page.locator('#review-tab')).to_contain_text('第 2 行')
                    page.locator('#revision-files').set_input_files(str(PROJECT / 'repaired.zip'))
                    page.locator('#response').fill('修复合成探针。')
                    page.locator('#rerun').click()
                    expect(page.locator('#resolved')).to_have_text('1')
                    page.set_viewport_size({'width': 390, 'height': 844})
                    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                    assert not errors and not model_requests
                    result = {
                        'checks_passed': 6, 'source_file_visible': True, 'source_line_visible': True,
                        'revision_closed': True, 'mobile_without_horizontal_overflow': True,
                        'browser_errors': errors, 'provider_calls': len(model_requests),
                    }
                finally:
                    browser.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(verify(args.report), ensure_ascii=False))
