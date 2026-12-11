"""Delayed-response acceptance for workspace identity, stale tasks and assistant context."""
import json
import time
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from verify_v4_ui import launch
from verify_v5_ui import guarded_server

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'evidence/final/product-upgrade'


def delayed(route, milliseconds):
    time.sleep(milliseconds / 1000)
    route.continue_()


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    checks, errors = [], []
    with guarded_server() as (url, forbidden), sync_playwright() as p:
        browser = launch(p)
        context = browser.new_context(viewport={'width': 1280, 'height': 800})
        page = context.new_page()
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(url)
        page.wait_for_function('state.input && !state.locked')
        page.locator('#run-review').click()
        page.wait_for_function('state.review && !state.locked')
        page.locator('[data-tab="history"]').click()
        page.locator('#save-session').click()
        page.wait_for_function("document.getElementById('session-status').textContent.includes('当前会话已保存')")
        saved = page.evaluate("fetch('/api/sessions').then(r => r.json()).then(r => r.sessions[0].id)")
        page.locator('[data-tab="review"]').click()

        page.route('**/api/review', lambda route: delayed(route, 650))
        page.evaluate('runReview = state.input; document.getElementById("run-review").click()')
        page.wait_for_timeout(100)
        page.evaluate('(id) => restoreSession(id)', saved)
        page.wait_for_timeout(900)
        identity = page.evaluate('({input: state.input, review: state.review?.input_snapshot})')
        assert identity['input'] == identity['review'], identity
        checks.append('late_review_response_cannot_overwrite_restored_workspace')

        page.unroute('**/api/review')
        page.evaluate('state.job = "missing-job"; state.semanticBusy = true; pollJob(state.generation, state.job)')
        page.wait_for_timeout(350)
        assert not page.evaluate('state.semanticBusy')
        assert page.evaluate('state.job') is None
        assert '重新发起' in page.locator('#semantic-status').inner_text()
        checks.append('missing_or_restarted_job_cannot_block_new_submission')

        page.route('**/api/workspace-assistant', lambda route: delayed(route, 1200))
        page.locator('#open-workspace-assistant').click()
        page.locator('#assistant-prompt').fill('总结当前稿件尚未完成的工作')
        page.locator('#assistant-send').click()
        page.evaluate('(id) => restoreSession(id)', saved)
        page.wait_for_timeout(900)
        expect(page.locator('#assistant-messages .assistant-answer')).to_have_count(0)
        checks.append('assistant_response_from_old_workspace_is_discarded')

        page.unroute('**/api/workspace-assistant')
        page.route('**/api/insights', lambda route: delayed(route, 650))
        page.evaluate('lunhengInsight.refresh(); reset()')
        page.wait_for_timeout(900)
        expect(page.locator('#quality-strip')).to_be_hidden()
        expect(page.locator('#cmd-quality')).to_be_hidden()
        checks.append('late_insights_response_cannot_reappear_after_reset')

        page.locator('#close-workspace-assistant').click()
        page.locator('#run-review').click()
        page.wait_for_function('state.review && !state.locked')
        page.locator('.sidebar [data-tab="graph"]').click()
        page.wait_for_selector('#graph-canvas .g-paragraph')
        page.locator('#graph-canvas .g-paragraph').first.focus()
        page.keyboard.press('Enter')
        expect(page.locator('.source-block.highlight').first).to_be_visible()
        checks.append('evidence_paragraph_node_supports_keyboard_activation')

        page.evaluate('''async () => {
          const db = await new Promise((resolve, reject) => {
            const req = indexedDB.open('lunheng-workspace', 1);
            req.onsuccess = () => resolve(req.result); req.onerror = () => reject(req.error);
          });
          const tx = db.transaction('drafts', 'readwrite');
          tx.objectStore('drafts').put({schema: 1, saved_at: new Date().toISOString(),
            input: state.input, response: '启动竞态草稿', route: 'review', filters: {}, jobs: {}}, 'current');
        }''')
        page.route('**/api/sample', lambda route: delayed(route, 700))
        page.reload()
        page.locator('#restore-draft').click()
        page.wait_for_timeout(1000)
        assert page.locator('#response').input_value() == '启动竞态草稿'
        assert '启动竞态草稿' not in page.evaluate('state.review?.input_snapshot?.manuscript?.paragraphs?.[0]?.text || ""')
        assert page.locator('#finding-total').inner_text() == '未开始'
        checks.append('late_startup_reset_cannot_overwrite_explicit_draft_restore')

        assert not errors, errors
        assert not forbidden, forbidden
        context.close()
        browser.close()
    report = {'checks': checks, 'browser_errors': errors, 'provider_calls': 0}
    (OUT / 'workspace-races-validation.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'checks': len(checks), 'provider_calls': 0}, ensure_ascii=False))


if __name__ == '__main__':
    main()
