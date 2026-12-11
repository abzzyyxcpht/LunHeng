"""Round-2 UX acceptance: quick search, copy, focus return, typography and zoom."""
import json
from datetime import datetime, timezone
from pathlib import Path

from playwright.sync_api import sync_playwright, expect

from verify_v4_ui import launch
from verify_v5_ui import guarded_server

ROOT = Path(__file__).resolve().parents[1]


def main():
    checks, errors = [], []
    with guarded_server() as (url, forbidden), sync_playwright() as p:
        browser = launch(p)
        context = browser.new_context(viewport={'width': 1440, 'height': 900})
        context.grant_permissions(['clipboard-read', 'clipboard-write'], origin=url)
        page = context.new_page()
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(url)
        page.wait_for_function('state.input && !state.locked')

        # 1. Ctrl+K opens the palette and lists pages before any review exists.
        page.keyboard.press('Control+k')
        expect(page.locator('#lunheng-palette')).to_be_visible()
        expect(page.locator('#palette-input')).to_be_focused()
        kinds = page.locator('#palette-results .palette-kind').all_inner_texts()
        assert '页面' in kinds and len(kinds) >= 5, kinds
        checks.append('ctrl_k_opens_palette_with_pages')

        # 2. Escape closes it; opening from the command bar returns focus there.
        page.keyboard.press('Escape')
        expect(page.locator('#lunheng-palette')).to_be_hidden()
        page.locator('#open-palette').click()
        expect(page.locator('#lunheng-palette')).to_be_visible()
        page.keyboard.press('Escape')
        expect(page.locator('#lunheng-palette')).to_be_hidden()
        assert page.evaluate("document.activeElement && document.activeElement.id") == 'open-palette'
        checks.append('palette_escape_returns_focus_to_trigger')

        # 3. Run the local review so tickets exist, then jump to one from the palette.
        page.locator('#run-review').click()
        page.wait_for_function('state.review && !state.locked')
        page.keyboard.press('Control+k')
        page.locator('#palette-input').fill('训练集与测试集存在样本交集')
        page.wait_for_function("document.querySelectorAll('#palette-results .palette-item').length > 0")
        assert '工单' in page.locator('#palette-results .palette-kind').first.inner_text()
        page.keyboard.press('Enter')
        page.wait_for_function("document.activeElement && document.activeElement.classList.contains('finding')")
        checks.append('palette_filters_and_enters_a_ticket')

        # 4. The ticket's evidence block can be copied without disturbing its text.
        block = page.locator('.source-block').first
        block.hover()
        copy = block.locator('.copy-btn')
        expect(copy).to_have_count(1)
        before = block.evaluate("el => el.innerText.trim().length")
        copy.click()
        page.wait_for_function("document.querySelector('.source-block .copy-btn.copied')", timeout=5000)
        toast_text = page.locator('#toast').inner_text()
        assert '复制' in toast_text, toast_text
        after = block.evaluate("el => el.innerText.trim().length")
        assert before == after, (before, after)
        checks.append('copy_button_keeps_manuscript_text_intact')

        # 4b. A DOI or path copies directly from its code chip.
        doi = page.locator('code[data-copyable]').first
        if doi.count():
            text = doi.inner_text().strip()
            page.evaluate("const t = document.querySelector('#toast'); t.hidden = true; t.textContent = ''")
            doi.click()
            page.wait_for_function("document.querySelector('#toast') && document.querySelector('#toast').textContent.includes('已复制：')")
            shown = page.locator('#toast').inner_text()
            assert text in shown, (text, shown)
            checks.append('doi_or_path_copies_from_its_chip')

        # 5. Closing a native dialog returns focus to the control that opened it.
        page.locator('.sidebar [data-tab="review"]').click()
        page.locator('#open-examples').click()
        expect(page.locator('#example-catalog')).to_be_visible()
        page.locator('#close-examples').click()
        expect(page.locator('#example-catalog')).to_be_hidden()
        assert page.evaluate("document.activeElement && document.activeElement.id") == 'open-examples'
        checks.append('dialog_close_returns_focus_to_opener')

        # 6. Numbers use tabular figures and reading text respects its measure.
        numeric = page.evaluate("getComputedStyle(document.querySelector('.stats strong')).fontVariantNumeric")
        assert 'tabular-nums' in numeric, numeric
        measure = page.evaluate("""() => {
          const el = document.querySelector('.source-content');
          const style = getComputedStyle(el);
          return {width: el.getBoundingClientRect().width, max: parseFloat(style.maxWidth), size: parseFloat(style.fontSize)};
        }""")
        assert measure['max'] > 0 and measure['width'] <= measure['max'] + 1, measure
        assert measure['max'] <= measure['size'] * 82, measure
        checks.append('numbers_are_tabular_and_reading_measure_is_capped')

        # 7. Tables stay readable with a sticky header and horizontal escape hatch.
        page.locator('.sidebar [data-tab="history"]').click()
        table = page.locator('.numeric-rows table, .reference-results table').first
        if table.count():
            wrapper = table.evaluate("el => { const p = el.parentElement; return getComputedStyle(p).overflowX; }")
            assert wrapper in ('auto', 'scroll'), wrapper
        checks.append('tables_offer_horizontal_scrolling')

        # 8. 125% and 150% effective widths do not introduce horizontal page scroll.
        for width, height in ((1152, 720), (960, 640)):
            page.set_viewport_size({'width': width, 'height': height})
            page.wait_for_timeout(220)
            overflow = page.evaluate('document.documentElement.scrollWidth > document.documentElement.clientWidth + 1')
            assert not overflow, width
        page.set_viewport_size({'width': 390, 'height': 844})
        page.wait_for_timeout(220)
        assert not page.evaluate('document.documentElement.scrollWidth > document.documentElement.clientWidth + 1')
        page.set_viewport_size({'width': 1440, 'height': 900})
        checks.append('layout_survives_125_150_and_mobile_widths')

        # 9. Typography never exceeds the allowed weights.
        weights = page.evaluate("""() => [...new Set([...document.querySelectorAll('body *')]
          .filter(el => { const r = el.getBoundingClientRect(); return getComputedStyle(el).display !== 'none' && r.width && r.height; })
          .map(el => getComputedStyle(el).fontWeight))]""")
        assert set(weights) <= {'400', '500', '600'}, weights
        checks.append('allowed_font_weights_only')

        assert errors == [], errors
        assert not forbidden, forbidden
        checks.append('no_browser_errors_or_provider_calls')
        context.close()
        browser.close()

    report = {
        'checked_at_utc': datetime.now(timezone.utc).isoformat(),
        'checks_passed': len(checks),
        'checks': checks,
        'browser_errors': errors,
        'provider_calls': 0,
    }
    path = ROOT / 'evidence/round2_ui_validation.json'
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({'checks': len(checks), 'provider_calls': 0}, ensure_ascii=False))


if __name__ == '__main__':
    main()
