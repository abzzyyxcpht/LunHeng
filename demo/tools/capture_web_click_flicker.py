"""Capture compositor frames and DOM work around real Web control clicks."""
from __future__ import annotations

import base64
import json
from pathlib import Path
import time

from PIL import Image, ImageChops, ImageDraw
from playwright.sync_api import sync_playwright

from verify_v4_ui import launch
from verify_v5_ui import guarded_server

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'evidence/click-stability/after/web'


def changed_ratio(before: Image.Image, after: Image.Image, excluded=None) -> float:
    if before.size != after.size:
        return 1.0
    diff = ImageChops.difference(before.convert('RGB'), after.convert('RGB')).convert('L')
    mask = Image.new('L', before.size, 255)
    if excluded:
        ImageDraw.Draw(mask).rectangle(excluded, fill=0)
    diff = ImageChops.multiply(diff.point(lambda value: 255 if value >= 18 else 0), mask)
    return diff.histogram()[255] / (before.width * before.height)


def capture_case(browser, url: str, name: str, selector: str, dpr: int = 1, scroll: int = 0) -> dict:
    output = OUT / name
    output.mkdir(parents=True, exist_ok=True)
    context = browser.new_context(viewport={'width': 1440, 'height': 900}, device_scale_factor=dpr)
    page = context.new_page()
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.goto(url)
    page.wait_for_function('state.input !== null && !state.locked')
    page.locator('#run-review').click()
    page.wait_for_function('state.review && !state.locked')
    page.wait_for_timeout(650)
    page.evaluate('''() => {
      window.__clickDiag = {mutations: [], animations: [], transitions: []};
      const observer = new MutationObserver(records => {
        window.__clickDiag.mutations.push(...records.map(record => ({
          type: record.type,
          target: record.target.id || record.target.className || record.target.nodeName,
          added: record.addedNodes.length,
          removed: record.removedNodes.length,
          at: performance.now(),
        })));
      });
      observer.observe(document.body, {childList: true, subtree: true, attributes: true,
        attributeFilter: ['class', 'hidden', 'style']});
      document.addEventListener('animationstart', event => window.__clickDiag.animations.push({
        name: event.animationName, target: event.target.id || event.target.className,
        pseudo: event.pseudoElement, at: performance.now(),
      }), true);
      document.addEventListener('transitionrun', event => window.__clickDiag.transitions.push({
        property: event.propertyName, target: event.target.id || event.target.className,
        pseudo: event.pseudoElement, at: performance.now(),
      }), true);
    }''')
    target = page.locator(selector).first
    target.scroll_into_view_if_needed()
    page.evaluate('(y) => window.scrollTo(0, y)', scroll)
    page.wait_for_timeout(200)
    baseline = page.screenshot(path=str(output / 'baseline.png'))
    baseline_image = Image.open(output / 'baseline.png')
    rect = target.bounding_box()
    excluded = None
    if rect:
        scale = dpr
        excluded = (max(0, int((rect['x'] - 16) * scale)), max(0, int((rect['y'] - 16) * scale)),
                    min(baseline_image.width, int((rect['x'] + rect['width'] + 16) * scale)),
                    min(baseline_image.height, int((rect['y'] + rect['height'] + 16) * scale)))
    session = context.new_cdp_session(page)
    frames = []

    def on_frame(event):
        data = base64.b64decode(event['data'])
        path = output / f"frame-{len(frames):04d}.png"
        path.write_bytes(data)
        frames.append({'file': path.name, 'received_at': time.perf_counter(),
                       'metadata': event.get('metadata', {})})
        session.send('Page.screencastFrameAck', {'sessionId': event['sessionId']})

    session.on('Page.screencastFrame', on_frame)
    session.send('Page.startScreencast', {'format': 'png', 'everyNthFrame': 1})
    started = time.perf_counter()
    for _ in range(3):
        target.click()
        page.wait_for_timeout(180)
    page.wait_for_timeout(500)
    session.send('Page.stopScreencast')
    final_bytes = page.screenshot(path=str(output / 'final.png'))
    final_image = Image.open(output / 'final.png')
    diagnostics = page.evaluate('window.__clickDiag')
    for frame in frames:
        frame['received_at'] = round(frame['received_at'] - started, 4)
        image = Image.open(output / frame['file'])
        frame['changed_from_baseline'] = round(changed_ratio(baseline_image, image, excluded), 6)
    significant = [frame for frame in frames if frame['changed_from_baseline'] > .002]
    report = {
        'selector': selector, 'device_scale_factor': dpr, 'frames': frames,
        'significant_frames': significant,
        'final_nonlocal_changed_ratio': changed_ratio(baseline_image, final_image, excluded),
        'diagnostics': diagnostics, 'browser_errors': errors,
    }
    (output / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    context.close()
    return report


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with guarded_server() as (url, forbidden), sync_playwright() as playwright:
        browser = launch(playwright)
        reports = [
            capture_case(browser, url, 'current-nav', '.sidebar .nav[data-tab="review"]'),
            capture_case(browser, url, 'active-filter', '.filter[data-filter="all"]', scroll=500),
        ]
        browser.close()
        assert not forbidden, forbidden
    summary = [{
        'name': report['selector'], 'frames': len(report['frames']),
        'significant': len(report['significant_frames']),
        'max_change': max((frame['changed_from_baseline'] for frame in report['frames']), default=0),
        'animations': report['diagnostics']['animations'],
        'mutation_records': len(report['diagnostics']['mutations']),
        'errors': report['browser_errors'],
    } for report in reports]
    (OUT / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == '__main__':
    main()
