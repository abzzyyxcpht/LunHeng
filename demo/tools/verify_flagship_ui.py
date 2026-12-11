"""Flagship layer acceptance: cockpit, evidence map, archive and command bar."""
import json
from datetime import datetime, timezone
from pathlib import Path

from playwright.sync_api import sync_playwright, expect

from verify_v4_ui import launch
from verify_v5_ui import guarded_server

ROOT = Path(__file__).resolve().parents[1]
SHOTS = ROOT / 'evidence/final'


CONTRAST_JS = r"""selectors => {
  const parse = value => (value.match(/[\d.]+/g) || []).slice(0, 3).map(Number);
  const lum = rgb => {
    const [r, g, b] = rgb.map(v => {
      const c = v / 255;
      return c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4);
    });
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  const bg = el => {
    for (let node = el; node; node = node.parentElement) {
      const value = getComputedStyle(node).backgroundColor;
      if (value && !/rgba\(0, 0, 0, 0\)|transparent/.test(value)) return parse(value);
    }
    return [252, 250, 246];
  };
  const out = [];
  for (const selector of selectors) {
    for (const el of document.querySelectorAll(selector)) {
      const rect = el.getBoundingClientRect();
      if (!rect.width || !rect.height || !(el.textContent || '').trim()) continue;
      const fg = parse(getComputedStyle(el).color), back = bg(el);
      const l1 = lum(fg), l2 = lum(back);
      const ratio = (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
      out.push({selector, ratio: Math.round(ratio * 100) / 100});
    }
  }
  return out;
}"""


def main():
    checks, errors = [], []
    with guarded_server() as (url, forbidden), sync_playwright() as p:
        browser = launch(p)
        context = browser.new_context(viewport={'width': 1440, 'height': 900})
        context.on('page', lambda page: page.on('pageerror', lambda error: errors.append(str(error))))
        page = context.new_page()
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(url)
        page.wait_for_function('state.input && !state.locked')

        expect(page.locator('.command-bar')).to_be_visible()
        assert page.locator('#cmd-material').inner_text().strip()
        checks.append('command_bar_shows_material_identity')

        page.locator('#run-review').click()
        page.wait_for_function('state.review && !state.locked')
        expect(page.locator('#quality-strip')).to_be_visible()
        page.wait_for_function("!document.getElementById('cmd-quality').hidden && /证据覆盖/.test(document.getElementById('cmd-quality-text').textContent)")
        checks.append('quality_strip_and_command_pill_use_real_review_insights')

        page.locator('.sidebar [data-tab="overview"]').click()
        expect(page.locator('#overview-tab')).to_be_visible()
        expect(page.locator('#overview-body .kpi')).to_have_count(6)
        overview_text = page.locator('#overview-body').inner_text()
        assert '工单总数' in overview_text and '证据锚点覆盖' in overview_text
        assert '这些指标如何计算' in overview_text
        assert page.evaluate("getComputedStyle(document.querySelector('#overview-body .kpi-grid')).gridTemplateColumns.split(' ').length") == 6
        ratios = page.evaluate(CONTRAST_JS, ['.kpi-label', '.kpi-note', '.overview-card .muted', '.risk-title', '.risk-state', '.dist-legend li'])
        assert ratios and all(item['ratio'] >= 4.5 for item in ratios), ratios
        page.screenshot(path=str(SHOTS / 'ui-overview.png'), full_page=True)
        checks.append('quality_cockpit_counts_and_definitions_are_visible')

        page.locator('.sidebar [data-tab="graph"]').click()
        expect(page.locator('#graph-tab')).to_be_visible()
        page.wait_for_selector('#graph-canvas .g-finding')
        findings = page.evaluate('state.review.findings.length')
        anchors = page.evaluate("new Set(state.review.findings.flatMap(f => (f.anchors||[]).map(a => a.paragraph_id || a.ref))).size")
        assert page.locator('#graph-canvas .g-finding').count() == findings
        assert page.locator('#graph-canvas .g-paragraph').count() == anchors
        page.locator('#graph-canvas .g-finding').first.click()
        expect(page.locator('#graph-detail h3')).to_be_visible()
        assert page.evaluate("document.querySelector('#graph-detail').getBoundingClientRect().width") >= 280
        ratios = page.evaluate(CONTRAST_JS, ['.graph-detail-text', '.anchor-jump span', '.anchor-jump em', '.graph-detail h4'])
        assert ratios and all(item['ratio'] >= 4.5 for item in ratios), ratios
        checks.append('evidence_map_renders_one_node_per_real_finding')

        first = page.locator('#graph-canvas .g-paragraph').first
        if first.count():
            first.scroll_into_view_if_needed()
            first.click()
            expect(page.locator('#review-tab')).to_be_visible()
            expect(page.locator('.source-block.highlight').first).to_be_visible()
            page.locator('.sidebar [data-tab="graph"]').click()
            checks.append('graph_node_returns_to_the_exact_manuscript_block')
        else:
            checks.append('graph_node_returns_to_the_exact_manuscript_block_skipped_no_anchor')

        page.locator('.sidebar [data-tab="history"]').click()
        page.locator('#save-session').click()
        page.wait_for_function("!document.getElementById('save-session').disabled")
        expect(page.locator('#dossier-board .dossier-card').first).to_be_visible()
        assert page.locator('#dossier-summary').inner_text().strip()
        page.screenshot(path=str(SHOTS / 'ui-archive.png'), full_page=True)
        checks.append('archive_card_is_built_from_the_saved_session')

        page.locator('.sidebar [data-tab="review"]').click()
        page.evaluate('window.scrollTo(0, 0)')
        page.wait_for_timeout(200)
        page.mouse.move(720, 640)
        page.mouse.wheel(0, 500)
        page.wait_for_timeout(250)
        assert page.evaluate('scrollY') > 0, 'page did not scroll on wheel'
        page.locator('#source-content').scroll_into_view_if_needed()
        page.wait_for_timeout(150)
        page.evaluate("document.getElementById('source-content').scrollTop = 0")
        pane = page.locator('#source-content').bounding_box()
        point_y = pane['y'] + min(160, pane['height'] / 2)
        page.mouse.move(pane['x'] + pane['width'] / 2, point_y)
        page.mouse.wheel(0, 320)
        page.wait_for_timeout(250)
        assert page.evaluate("document.getElementById('source-content').scrollTop") > 0, 'inner pane did not scroll'
        page.evaluate("const e=document.getElementById('source-content'); e.scrollTop=e.scrollHeight")
        before = page.evaluate('scrollY')
        page.mouse.move(pane['x'] + pane['width'] / 2, point_y)
        page.mouse.wheel(0, 420)
        page.wait_for_timeout(250)
        assert page.evaluate('scrollY') > before, 'wheel did not chain from a pane at its end'
        behaviours = page.evaluate("['#source-content','#findings'].map(s => getComputedStyle(document.querySelector(s)).overscrollBehavior)")
        assert behaviours == ['auto', 'auto'], behaviours
        checks.append('wheel_scrolls_page_and_chains_from_inner_panes_without_trapping')

        page.locator('#step-report').click()
        page.wait_for_timeout(700)
        frame = page.locator('#report-preview-frame')
        assert frame.count() == 1
        inner = frame.evaluate("f => { const d=f.contentDocument; return d && d.scrollingElement ? d.scrollingElement.scrollHeight > d.scrollingElement.clientHeight : false }")
        assert inner, 'report dialog frame is not scrollable'
        page.locator('#close-report-preview').click()
        checks.append('report_dialog_scrolls_inside_its_frame_and_closes')

        design = page.evaluate("""() => {
          const weights = [...new Set([...document.querySelectorAll('body *')]
            .filter(e => { const r=e.getBoundingClientRect(), c=getComputedStyle(e);
              return c.display!=='none' && r.width && r.height && (e.textContent||'').trim(); })
            .map(e => getComputedStyle(e).fontWeight))];
          const bar = document.querySelector('.command-bar').getBoundingClientRect();
          return {weights, barHeight: bar.height};
        }""")
        assert set(design['weights']) <= {'400', '500', '600'}, design['weights']
        assert 56 <= design['barHeight'] <= 84, design['barHeight']
        checks.append('flagship_typography_and_command_bar_geometry_pass')
        overflow = page.evaluate('document.documentElement.scrollWidth > document.documentElement.clientWidth')
        assert not overflow
        page.set_viewport_size({'width': 390, 'height': 844})
        page.wait_for_timeout(250)
        narrow = page.evaluate('document.documentElement.scrollWidth > document.documentElement.clientWidth')
        assert not narrow
        page.set_viewport_size({'width': 1440, 'height': 900})
        checks.append('new_views_fit_desktop_and_narrow_viewports')

        assert errors == [], errors
        assert not forbidden, forbidden
        checks.append('no_browser_errors_or_provider_calls')
        context.close()
        browser.close()

    report = {'checked_at_utc': datetime.now(timezone.utc).isoformat(), 'checks_passed': len(checks),
              'checks': checks, 'browser_errors': errors, 'provider_calls': 0}
    path = ROOT / 'evidence/flagship_ui_validation.json'
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'checks': len(checks), 'provider_calls': 0}, ensure_ascii=False))


if __name__ == '__main__':
    main()
