"""Product-upgrade acceptance for routing, freshness, navigation and stable visuals."""
import json
from datetime import datetime, timezone
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from verify_v4_ui import launch
from verify_v5_ui import guarded_server

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'evidence/final/product-upgrade'
ROUTES = ('review', 'evidence', 'counter', 'changes', 'workflow', 'history', 'about', 'graph', 'overview')


def main():
    checks, errors = [], []
    OUT.mkdir(parents=True, exist_ok=True)
    with guarded_server() as (url, forbidden), sync_playwright() as p:
        browser = launch(p)
        context = browser.new_context(viewport={'width': 1440, 'height': 900})
        page = context.new_page()
        page.on('pageerror', lambda error: errors.append(str(error)))

        for route in ROUTES:
            page.goto(f'{url}/#{route}')
            page.wait_for_function('typeof state !== "undefined" && state.input !== null && !state.locked')
            expect(page.locator(f'#{route}-tab')).to_be_visible()
            assert page.evaluate('location.hash') == f'#{route}'
        checks.append('all_nine_routes_restore_from_direct_hash')

        page.locator('.sidebar [data-tab="review"]').click()
        page.locator('#run-review').click()
        page.wait_for_function('state.review && !state.locked')
        page.wait_for_function('!document.getElementById("cmd-quality").hidden')
        page.locator('.sidebar [data-tab="overview"]').click()
        page.wait_for_selector('#overview-body .kpi')
        expect(page.locator('#overview-body .coverage-role')).to_have_count(5)
        expect(page.locator('#overview-body .checklist-row')).to_have_count(7)
        assert '5 / 5' in page.locator('#overview-body .coverage-card').inner_text()
        assert '不代表期刊录用标准' in page.locator('#overview-body .checklist-card').inner_text()
        checks.append('quality_overview_exposes_real_rule_coverage_and_submission_checklist')

        page.locator('.sidebar [data-tab="review"]').click()
        page.locator('#finding-severity').select_option('high')
        expect(page.locator('#findings .finding')).to_have_count(2)
        page.locator('#finding-role').select_option('data')
        expect(page.locator('#findings .finding')).to_have_count(1)
        assert '训练集与测试集' in page.locator('#findings .finding h3').inner_text()
        page.locator('#finding-severity').select_option('all')
        page.locator('#finding-role').select_option('all')
        page.locator('#finding-location').select_option('reference')
        expect(page.locator('#findings .finding')).to_have_count(1)
        page.locator('#finding-location').select_option('all')
        checks.append('finding_triage_combines_severity_role_and_location')

        page.locator('.sidebar [data-tab="graph"]').click()
        page.wait_for_selector('#evidence-chain .chain-node')
        expect(page.locator('#evidence-chain .chain-node[data-origin="deterministic"]')).to_have_count(4)
        expect(page.locator('#evidence-chain .chain-timeline-item')).to_have_count(1)
        assert '模型建议不等于事实' in page.locator('#evidence-chain').inner_text()
        page.locator('.sidebar [data-tab="review"]').click()
        checks.append('unified_evidence_chain_uses_real_api_and_preserves_origin_boundaries')

        page.locator('.sidebar [data-tab="history"]').click()
        page.locator('#save-session').click()
        page.wait_for_function("document.getElementById('session-status').textContent.includes('当前会话已保存')")
        expect(page.locator('#recent-session')).to_be_visible()
        assert '合成小样本' in page.locator('#recent-session').inner_text()
        page.locator('#recent-session').click()
        page.wait_for_function('state.review && !state.locked')
        assert page.evaluate('state.review.input_snapshot.manuscript.title').startswith('合成小样本')
        checks.append('home_recent_session_is_a_real_restorable_record')

        page.keyboard.press('Control+k')
        page.locator('#palette-input').fill('预览作者报告')
        expect(page.locator('#palette-results .palette-kind').first).to_have_text('操作')
        page.keyboard.press('Enter')
        expect(page.locator('#report-preview')).to_be_visible()
        page.locator('#close-report-preview').click()
        checks.append('command_palette_executes_real_report_action')

        page.locator('#open-workspace-assistant').click()
        expect(page.locator('#workspace-assistant')).to_be_visible()
        page.locator('#assistant-prompt').fill('帮我定位尚未解决的问题')
        page.locator('#assistant-send').click()
        page.wait_for_selector('#assistant-messages .assistant-action')
        assert '本地确定性工具' in page.locator('#assistant-messages').inner_text()
        page.locator('#assistant-messages .assistant-action').first.click()
        expect(page.locator('#review-tab')).to_be_visible()
        expect(page.locator('.source-block.highlight').first).to_be_visible()
        checks.append('workspace_assistant_returns_real_actions_that_locate_evidence')

        page.evaluate('window.scrollTo(0, 560)')
        page.wait_for_timeout(150)
        page.locator('.sidebar [data-tab="overview"]').click()
        page.wait_for_selector('#overview-body .kpi')
        page.locator('.sidebar [data-tab="review"]').click()
        assert page.evaluate('scrollY') > 300, 'review scroll position was not restored'
        checks.append('workspace_scroll_position_survives_tab_roundtrip')

        page.locator('#show-input').click()
        document = page.evaluate('state.input')
        document['manuscript']['paragraphs'][0]['text'] += ' 材料新鲜度验收。'
        page.locator('#input-json').fill(json.dumps(document, ensure_ascii=False))
        page.locator('#apply-input').click()
        expect(page.locator('#quality-strip .qs-stale')).to_be_visible()
        assert page.evaluate('state.dirty')
        checks.append('quality_snapshot_marks_previous_review_stale_immediately')

        page.locator('.sidebar [data-tab="overview"]').click()
        page.wait_for_selector('#overview-body .overview-head')
        expect(page.locator('#overview-body .stamp.stale')).to_have_text('材料已更改')
        page.go_back()
        expect(page.locator('#review-tab')).to_be_visible()
        page.go_forward()
        expect(page.locator('#overview-tab')).to_be_visible()
        checks.append('browser_back_forward_restores_new_analysis_routes')

        page.evaluate('window.scrollTo(0, 0); if (document.activeElement) document.activeElement.blur()')
        page.wait_for_timeout(500)
        expect(page.locator('#overview-body .kpi').first).to_be_visible()
        opacity = page.locator('#overview-tab').evaluate('el => getComputedStyle(el).opacity')
        assert float(opacity) == 1, opacity
        page.screenshot(path=str(OUT / 'overview-1440.png'), full_page=True)
        checks.append('overview_screenshot_waits_for_visible_stable_content')

        page.locator('.sidebar [data-tab="review"]').click()
        page.locator('#response').fill('这段作者说明尚未保存，刷新后应由作者选择恢复。')
        page.wait_for_timeout(700)
        page.reload()
        page.wait_for_function('typeof state !== "undefined" && state.input !== null && !state.locked')
        expect(page.locator('#draft-recovery-banner')).to_be_visible()
        assert '不会覆盖当前工作' in page.locator('#draft-recovery-banner').inner_text()
        page.locator('#restore-draft').click()
        expect(page.locator('#response')).to_have_value('这段作者说明尚未保存，刷新后应由作者选择恢复。')
        assert '材料新鲜度验收' in page.locator('#input-json').input_value()
        assert page.locator('#restore-draft').is_hidden()
        checks.append('indexeddb_draft_requires_explicit_restore_and_preserves_author_response')

        assert not errors, errors
        assert not forbidden, forbidden
        context.close()
        browser.close()

    report = {
        'checked_at_utc': datetime.now(timezone.utc).isoformat(),
        'checks_passed': len(checks),
        'checks': checks,
        'browser_errors': errors,
        'provider_calls': 0,
    }
    (OUT / 'task1-validation.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'checks': len(checks), 'provider_calls': 0}, ensure_ascii=False))


if __name__ == '__main__':
    main()
