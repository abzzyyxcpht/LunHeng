"""Regression for Web click flicker, same-state DOM work and scroll jumps."""
import json
from pathlib import Path

from playwright.sync_api import sync_playwright

from verify_v4_ui import launch
from verify_v5_ui import guarded_server

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'evidence/click-stability'


def main():
    with guarded_server() as (url, forbidden), sync_playwright() as playwright:
        browser = launch(playwright)
        context = browser.new_context(viewport={'width': 1440, 'height': 900})
        page = context.new_page()
        page.goto(url)
        page.wait_for_function('state.input !== null && !state.locked')
        page.locator('#run-review').click()
        page.wait_for_function('state.review && !state.locked')
        page.wait_for_timeout(500)

        page.evaluate('window.scrollTo(0, 520)')
        before_scroll = page.evaluate('scrollY')
        for _ in range(30):
            page.locator('.sidebar .nav[data-tab="review"]').click()
        after_scroll = page.evaluate('scrollY')
        assert after_scroll == before_scroll, ('当前导航造成滚动跳动', before_scroll, after_scroll)

        page.evaluate('''() => {
          window.__stability = {animations: [], findings: [...document.querySelectorAll('#findings .finding')]};
          document.addEventListener('animationstart', event => {
            if (event.animationName === 'evidence-in') window.__stability.animations.push(event.animationName);
          }, true);
        }''')
        for _ in range(30):
            page.locator('.filter[data-filter="all"]').click()
        page.wait_for_timeout(250)
        result = page.evaluate('''() => ({
          animations: window.__stability.animations,
          sameNodes: window.__stability.findings.every((node, index) =>
            node === document.querySelectorAll('#findings .finding')[index]),
        })''')
        assert result['sameNodes'], '当前筛选重建了全部工单节点'
        assert not result['animations'], '当前筛选重放了证据淡入动画'

        page.locator('.filter[data-filter="confirmed"]').click()
        assert page.locator('#findings .finding').count() == 3, '真实筛选没有更新工单'
        page.locator('.filter[data-filter="all"]').click()
        assert page.locator('#findings .finding').count() == 4, '恢复全部工单失败'
        page.locator('.filter[data-filter="confirmed"]').click()
        page.keyboard.press('Control+k')
        page.locator('#palette-input').fill('训练集与测试集')
        page.keyboard.press('Enter')
        page.wait_for_timeout(200)
        assert page.locator('.filter[data-filter="all"]').evaluate('el => el.classList.contains("active")'), \
            '命令面板定位后按钮选中态未同步'
        page.locator('.filter[data-filter="all"]').click()
        assert page.locator('.filter[data-filter="all"]').evaluate('el => el.classList.contains("active")')
        page.locator('.sidebar .nav[data-tab="overview"]').click()
        page.wait_for_selector('#overview-body .kpi')
        assert page.locator('#overview-tab').is_visible(), '真实路由切换失败'

        assert not forbidden, forbidden
        context.close()
        browser.close()
    OUT.mkdir(parents=True, exist_ok=True)
    report = {'checks': 6, 'same_route_scroll_stable': True, 'same_filter_nodes_stable': True,
              'no_replayed_evidence_animation': True, 'real_filter_updates': True,
              'real_navigation_updates': True, 'provider_calls': 0}
    (OUT / 'web-regression.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False))


if __name__ == '__main__':
    main()
